#!/bin/bash
set -e
mkdir -p /logs/verifier
cd /repo

if pytest --rootdir=/repo -rA /tests/test_deprecation_metadata.py > /logs/verifier/test_output.log 2>&1; then
    echo "1" > /logs/verifier/reward.txt
    echo "FEATURE_TESTS_PASSED"
    exit 0
else
    echo "0" > /logs/verifier/reward.txt
    echo "FEATURE_TESTS_FAILED"
    exit 1
fi
