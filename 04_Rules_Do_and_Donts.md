> [!NOTE]
> **HISTORICAL REFERENCE (SUPERSEDED):** This document belongs to the Innodata AI Hackathon Track 1 (Coding Task Factory) phase of Workee. Its hackathon-specific product scope restrictions no longer apply; see `PRODUCT_VISION.md` and `PRODUCT_SCOPE.md`.

# Coding Task Factory — Rules, Do's & Don'ts

This is the project's operating rulebook. It separates event constraints, engineering, quality, security, workflow and presentation rules.

## 1. Source-of-truth rules

**Do**
- Follow latest official organizer guide and submission interface.
- Record event requirements and revisions.
- Ask organizers when guide, slide or spoken session conflict.
- Label facts, assumptions, team decisions and optional enhancements.
- Preserve exact required package schema.

**Don't**
- Invent missing event rules.
- Silently resolve contradictions.
- Treat a spoken example as overriding written requirements.
- Call optional mutation/blind-solver checks mandatory unless organizers say so.
- Assume extra package counts are accepted without confirmation.

## 2. Repository and commit rules

**Do**
- Use only repositories permitted by latest event instructions.
- Record repository URL and full 40-character base SHA.
- Prefer stable release/tag where appropriate.
- Verify and record license.
- Run baseline tests before task generation.
- Keep repository-specific operations inside adapters.
- Re-check base commit before patching/validating.

**Don't**
- Use arbitrary repositories if guide restricts source repositories.
- Use a moving branch as the only version identifier.
- Claim support before adapter testing.
- Generate tasks on a failing baseline without diagnosis.
- Treat GitHub tree inspection as proof that code builds/tests pass.

## 3. Task generation rules

**Do**
- Generate realistic feature-development tasks within written scope.
- Write precise requirements and observable acceptance criteria.
- Include edge cases and constraints.
- Ensure tasks are substantive and feasible.
- Generate a candidate pool and select after review.
- Record acceptance/rejection reasons.
- Target at least five distinct accepted tasks under the supplied written guide.
- Include additional accepted tasks only if submission rules allow and they pass the same gates.

**Don't**
- Lower quality thresholds to increase count.
- Treat label/colour/text changes as meaningful variation.
- Submit vague requirements without observable behaviour.
- Generate bug-fix tasks under the written guide unless organizers explicitly clarify they are allowed.
- Claim novelty just because a new symbol/file was added.
- Force five tasks if fewer are valid; report the shortfall and continue improving.

## 4. Reference implementation rules

**Do**
- Generate patch against exact pinned commit.
- Verify patch applies cleanly.
- Run build/compile checks after patch.
- Check every acceptance criterion.
- Keep patch focused.
- Record manual corrections.
- Store solution in required `solution/` location.

**Don't**
- Hide manual code changes while claiming fully AI-generated output.
- Include unrelated refactors.
- Claim code works based only on LLM review.
- Expose reference solution to evaluated coding agent.

## 5. Test and validation rules

**Do**
- Verify original baseline first.
- Run required NOP and Oracle states.
- Ensure feature tests fail without feature for intended behavioural reason.
- Ensure regression tests pass without feature.
- Ensure feature and regression tests pass with reference patch.
- Separate infrastructure failures from behavioural failures.
- Preserve raw logs and commands.
- Use repository-native language, dependencies and test runner.
- Check tests correspond to task requirements.
- Verify from clean environment.

**Don't**
- Count Docker crash, missing dependency or compile failure as valid feature failure.
- Accept task when Oracle fails.
- Accept task when regression tests fail.
- Infer test quality from NOP/Oracle alone.
- Fabricate logs, rewards, counts or metrics.
- Silently skip failing tests.
- Leak hidden tests or solution patches to evaluated agent.

## 6. Mutation testing rules

**Do**
- Use controlled, explainable mutations.
- Record each mutant and test outcome.
- Separate killed, surviving, invalid and equivalent mutants.
- Investigate survivors for test gaps.
- Treat results as evidence about test strength.
- Report method and limitations.

**Don't**
- Treat every survivor as proof task is bad.
- Count compile-invalid mutants as test kills.
- Claim mutation score proves correctness.
- Build a generic mutation framework at the expense of validating packages.
- Substitute mutation testing for NOP, Oracle or regression.

## 7. Blind solver rules

**Do**
- Confirm external solver use is permitted.
- Use independent model where practical.
- Give only task instruction and permitted original repository.
- Hide reference patch and hidden tests.
- Record model, prompt, attempts, time and result.
- Treat success as supporting evidence.

**Don't**
- Let solver access reference implementation.
- Treat solver failure as automatic proof of ambiguity.
- Treat one model's success as proof every agent can solve it.
- Hide limitations or retry count.

## 8. Meaningful variation rules

**Do**
- Compare behaviour, requirements, interactions, modules, APIs and test scenarios.
- Maintain task-to-task distinctness matrix.
- Select tasks exercising different functional capabilities.
- Reject duplicates and superficial variants.
- Show matrix in demo.

**Don't**
- Count text/colour/naming changes as meaningful variation.
- Generate five tasks that are the same operation in different files.
- Rely only on embeddings or LLM score to prove distinctness.
- Claim diversity without explaining behavioural differences.

## 9. Reusability and adapter rules

**Do**
- Keep common pipeline repository-agnostic.
- Define clear adapter interface.
- Keep language-specific setup/build/test commands inside adapters.
- Demonstrate same common pipeline on a second permitted repository if feasible.
- Document adapter capabilities and limits.

**Don't**
- Hardcode Click paths/commands in common orchestrator.
- Fork whole factory for every repository.
- Claim cross-repository support based only on architecture diagrams.
- Build adapters for unsupported repos to advertise breadth.

## 10. Security and execution rules

**Do**
- Run repository code/tests in isolated containers.
- Use resource/time limits where feasible.
- Keep API keys in environment variables or approved secret storage.
- Avoid printing secrets in logs.
- Restrict network access during execution where practical.
- Isolate each task workspace.
- Record tool and dependency versions.

**Don't**
- Execute untrusted repo scripts directly on host.
- Commit API keys/tokens.
- Reuse modified workspace across tasks.
- Ignore dependency/environment failures.
- Create exploit-oriented or harmful security tasks without explicit organizer approval and safe scope.

## 11. Reproducibility and reporting rules

**Do**
- Record repository, commit, environment, dependencies, commands and run IDs.
- Version prompts and generation configuration.
- Store exact patches and tests.
- Rerun accepted packages from clean environments.
- Distinguish deterministic validation from nondeterministic AI generation.
- Include failure cases, rejected candidates and manual fixes.
- Use real outputs in demo.

**Don't**
- Claim AI generation is fully deterministic.
- Claim repeatability without reruns.
- Replace logs with mock screenshots.
- Present illustrative metrics as measured.
- Hide tasks that failed validation.

## 12. Product scope rules

**Do**
- Prioritize factory pipeline and validation evidence.
- Build working CLI before polished dashboard.
- Keep dashboard focused on real status and evidence.
- Add features only when they strengthen validity, repeatability, meaningful variation or impact.

**Don't**
- Turn product into generic GitHub code auditor.
- Prioritize dummy-user simulation or product-management reports.
- Build complex SaaS for prototype.
- Add agents, RAG or embeddings for appearance alone.
- Let UI become more complete than engine.

## 13. Team workflow rules

**Do**
- Assign ownership for adapters, generation, tests/validation and docs.
- Use version control and reviewable commits.
- Review generated tasks and patches before acceptance.
- Maintain blocker list and decision log.
- Freeze scope before final integration.
- Keep known-issues list.

**Don't**
- Make unreviewed changes directly to final branch.
- Duplicate work without agreeing interfaces.
- Leave integration until final day.
- Hide uncertainty from teammates.

## 14. Judge communication rules

**Do**
- Explain factory workflow.
- Show baseline, NOP and Oracle evidence.
- Show why candidates were rejected.
- Demonstrate meaningful task variation.
- Show real mutation detection if implemented.
- Explain coding-agent evaluation use case.
- State limitations honestly.

**Don't**
- Claim "100% accurate", "fully autonomous" or "perfectly novel".
- Claim all repositories supported without proof.
- Present generated task count as the main achievement.
- Confuse dashboard with working factory.
- Fake live results or conceal manual interventions.

## 15. Final task acceptance checklist

A task may be marked **accepted** only when all mandatory items are satisfied:

- [ ] Supported repository and exact base commit recorded.
- [ ] License and required metadata recorded.
- [ ] Baseline build/tests pass.
- [ ] Task is substantive and in-scope feature development.
- [ ] Requirements are clear and testable.
- [ ] Feature is not already implemented in baseline.
- [ ] Task is meaningfully distinct from accepted tasks.
- [ ] Reference patch applies cleanly.
- [ ] Reference implementation satisfies requirements.
- [ ] NOP feature tests fail for intended reason.
- [ ] NOP regression tests pass.
- [ ] Oracle feature tests pass.
- [ ] Oracle regression tests pass.
- [ ] Package matches organizer interface.
- [ ] Evaluated agent cannot access solution or hidden tests.
- [ ] Logs and evidence are saved.
- [ ] Clean rerun is reproducible.

Record additional checks such as mutation testing and blind solver separately, including `not_run` when not performed.

**Final rule: A generated task is only a candidate. A validated task is an output.**
