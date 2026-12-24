"""Supervised LoRA fine-tuning of a pinned local SmolLM2-135M route model.

No Hugging Face Jobs or APIs. Training uses a fixed authored corpus, separate
validation selection and one final held-out test comparison against the base.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import random
import sys
import time
import math
from collections import Counter

# Run even from isolated training venv without installing Workee dependencies.
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"src"))
from task_factory.model.neural import BASE_MODEL, BASE_REVISION, LABELS, prompt, load_optional
from task_factory.model.router import ROLES, data_fingerprint
from task_factory.model.training import validate_partitions


def summarize(probabilities, rows, threshold):
    correct=accepted=accepted_correct=other_action=0
    counts=Counter()
    matrix={r:{r2:0 for r2 in ROLES} for r in ROLES}
    for probs,row in zip(probabilities,rows):
        idx=max(range(len(ROLES)),key=lambda i:probs[i]); pred=ROLES[idx]; y=row["role"]
        matrix[y][pred]+=1
        correct+=int(pred==y)
        counts[y]+=1
        if probs[idx]>=threshold and pred!="other":
            accepted+=1;accepted_correct+=int(pred==y);other_action+=int(y=="other")
    return {"examples":len(rows),"accuracy":round(correct/len(rows),6),"correct":correct,
            "accepted":accepted,"accepted_precision":round(accepted_correct/accepted,6) if accepted else None,
            "out_of_scope_actions_proposed":other_action,"confusion_matrix":matrix}


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--base",type=Path,required=True,help="Trusted local pinned model files")
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--epochs",type=int,default=4)
    p.add_argument("--batch-size",type=int,default=8)
    p.add_argument("--threads",type=int,default=6)
    p.add_argument("--bf16",action="store_true",help="Use BF16 frozen base (requires CPU support)")
    a=p.parse_args()
    if a.output.exists(): raise SystemExit("Output already exists; choose a new directory.")
    if not 1<=a.epochs<=10 or not 1<=a.batch_size<=16: raise SystemExit("Invalid bounded training settings.")
    torch,transformers,peft=load_optional()
    torch.set_num_threads(a.threads)
    torch.manual_seed(42);random.seed(42)
    start=time.monotonic()
    parts=validate_partitions()
    dtype=torch.bfloat16 if a.bf16 else torch.float32
    tokenizer=transformers.AutoTokenizer.from_pretrained(str(a.base),local_files_only=True,trust_remote_code=False)
    tokenizer.padding_side="left"
    if tokenizer.pad_token_id is None:tokenizer.pad_token=tokenizer.eos_token
    ids=[tokenizer.encode(label,add_special_tokens=False) for label in LABELS]
    assert all(len(x)==1 for x in ids)
    label_ids=[x[0] for x in ids]
    base=transformers.AutoModelForCausalLM.from_pretrained(str(a.base),local_files_only=True,trust_remote_code=False,use_safetensors=True,torch_dtype=dtype)
    model=peft.get_peft_model(base,peft.LoraConfig(r=8,lora_alpha=16,target_modules=["q_proj","v_proj"],lora_dropout=0.05,task_type="CAUSAL_LM"))
    trainable,total=model.get_nb_trainable_parameters()
    print("Trainable parameters:",trainable,"of",total,flush=True)
    opt=torch.optim.AdamW([p for p in model.parameters() if p.requires_grad],lr=0.002,weight_decay=0.01)
    loss_fn=torch.nn.CrossEntropyLoss()
    def inputs(rows):
        enc=tokenizer([prompt(tokenizer,r["text"]) for r in rows],return_tensors="pt",padding=True,truncation=True,max_length=256)
        positions=enc["attention_mask"].long().cumsum(-1)-1
        positions.masked_fill_(enc["attention_mask"]==0,0)
        return enc,positions,torch.tensor([ROLES.index(r["role"]) for r in rows])
    def logits(rows):
        enc,pos,y=inputs(rows)
        out=model(**enc,position_ids=pos,logits_to_keep=1,use_cache=False).logits[:,-1,label_ids].float()
        return out,y
    def eval_prob(rows):
        model.eval()
        result=[];nll=0.0
        with torch.inference_mode():
            for i in range(0,len(rows),a.batch_size):
                out,y=logits(rows[i:i+a.batch_size])
                nll+=float(loss_fn(out,y))*len(y)
                result.extend(torch.softmax(out,dim=-1).tolist())
        return result,nll/len(rows)
    with model.disable_adapter():
        base_val,base_loss=eval_prob(parts["validation"])
    print("Base validation",summarize(base_val,parts["validation"],0.5)["accuracy"],"loss",base_loss,flush=True)
    best=None;best_key=(-1.0,-math.inf);epochs=[]
    rng=random.Random(42)
    for epoch in range(a.epochs):
        shuffled=parts["train"].copy();rng.shuffle(shuffled);model.train();total_loss=0
        for i in range(0,len(shuffled),a.batch_size):
            rows=shuffled[i:i+a.batch_size]
            opt.zero_grad(set_to_none=True)
            out,y=logits(rows); loss=loss_fn(out,y);loss.backward()
            torch.nn.utils.clip_grad_norm_([p for p in model.parameters() if p.requires_grad],1.0)
            opt.step();total_loss+=float(loss.detach())*len(rows)
        val,val_loss=eval_prob(parts["validation"]);score=summarize(val,parts["validation"],0.5)["accuracy"]
        epochs.append({"epoch":epoch+1,"train_loss":round(total_loss/len(shuffled),6),"validation_loss":round(val_loss,6),"validation_accuracy":score})
        print(epochs[-1],"elapsed",round(time.monotonic()-start,1),flush=True)
        if (score,-val_loss)>best_key:
            best_key=(score,-val_loss);best={k:v.detach().cpu().clone() for k,v in peft.get_peft_model_state_dict(model).items()}
    assert best is not None
    peft.set_peft_model_state_dict(model,best)
    val,_=eval_prob(parts["validation"])
    threshold=1.0;best_accepted=-1
    for cut in (0.40,0.50,0.60,0.70,0.80,0.85,0.90,0.95,0.99,1.0):
        result=summarize(val,parts["validation"],cut)
        if (result["accepted_precision"] or 0)>=0.90 and result["out_of_scope_actions_proposed"]==0 and result["accepted"]>best_accepted:
            threshold=cut;best_accepted=result["accepted"]
    # Freeze checkpoint and threshold before inspecting held-out test partition.
    test,_=eval_prob(parts["test"])
    with model.disable_adapter():
        base_test,_=eval_prob(parts["test"])
    metrics={"base_model":BASE_MODEL,"base_revision":BASE_REVISION,
             "base_safetensors_sha256":hashlib.sha256((a.base/"model.safetensors").read_bytes()).hexdigest(),
             "dataset_sha256":data_fingerprint(),"training_examples":len(parts["train"]),"validation_examples":len(parts["validation"]),
             "test_examples":len(parts["test"]),"method":"LoRA supervised constrained next-token role classification",
             "trainable_parameters":trainable,"total_parameters":total,"seed":42,"dtype":str(dtype),
             "batch_size":a.batch_size,"learning_rate":0.002,"epochs":epochs,"validation_threshold":threshold,
             "base_validation":summarize(base_val,parts["validation"],threshold),"adapter_validation":summarize(val,parts["validation"],threshold),
             "base_test":summarize(base_test,parts["test"],threshold),"adapter_test":summarize(test,parts["test"],threshold),
             "seconds":round(time.monotonic()-start,2),"limitations":"Small authored role-classification benchmark, not a code-generation or general intelligence evaluation."}
    a.output.mkdir(parents=True)
    # Save adapter only, not the upstream foundation weights.
    model.save_pretrained(str(a.output),safe_serialization=True)
    # Do not ship a training-computer filesystem location in the adapter config.
    config_path=a.output/"adapter_config.json"
    config=json.loads(config_path.read_text())
    config["base_model_name_or_path"]=BASE_MODEL
    config["revision"]=BASE_REVISION
    config_path.write_text(json.dumps(config,indent=2)+"\n")
    metrics["adapter_safetensors_sha256"]=hashlib.sha256((a.output/"adapter_model.safetensors").read_bytes()).hexdigest()
    (a.output/"metrics.json").write_text(json.dumps(metrics,indent=2)+"\n")
    print("FINISHED",json.dumps({k:v for k,v in metrics.items() if k in ("trainable_parameters","base_test","adapter_test","validation_threshold","seconds")}),flush=True)


if __name__=="__main__":
    main()
