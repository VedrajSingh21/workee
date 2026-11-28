#!/bin/bash
set -e

mkdir -p /logs/verifier

if [ -f /tmp/smoke_test.txt ] && [ "$(cat /tmp/smoke_test.txt)" = "HARBOR_0_25_VERIFIED" ]; then
    echo "1" > /logs/verifier/reward.txt
    echo "SMOKE_TEST_PASSED"
    exit 0
else
    echo "0" > /logs/verifier/reward.txt
    echo "SMOKE_TEST_FAILED"
    exit 1
fi
