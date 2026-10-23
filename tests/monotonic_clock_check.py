"""Check actual Go host/source ns fixtures without asserting timer accuracy."""
import argparse
from pathlib import Path
from scripts.validate_contracts import load_document,validate_document


def check(root):
    source=load_document((root/'source.json').read_text('utf8'))
    bound=load_document((root/'binding.json').read_text('utf8'))
    validate_document('producer-monotonic-bound-anchor',source)
    validate_document('producer-monotonic-binding',bound)
    assert bound['producer']==source and bound['clock_error_bound_ns'] is None
    assert bound['h1_eligible'] is False and bound['h2_eligible'] is False
    print('Go/Python monotonic clock source/ledger/interval/projection agree; accuracy unverified')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--input',type=Path,required=True)
    check(p.parse_args().input)
