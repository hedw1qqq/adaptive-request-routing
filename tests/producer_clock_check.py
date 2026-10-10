"""Validate Go-emitted synthetic clock records, not precision evidence."""
import argparse
from pathlib import Path
from scripts.validate_contracts import load_document, validate_document


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--input', type=Path, required=True)
    args = parser.parse_args()
    count = 0
    for path in sorted(args.input.glob('*.json')):
        name = 'producer-binding' if path.name.endswith('-producer-binding.json') else 'producer-anchor'
        document = load_document(path.read_text('utf-8'))
        validate_document(name, document)
        if name == 'producer-binding':
            assert document['clock_error_bound_ns'] is None
            assert not document['h1_eligible'] and not document['h2_eligible']
        count += 1
    assert count >= 4, 'missing synthetic/native producer clock fixtures'
    print(f'{count} producer clock contracts validated; accuracy remains unknown')


if __name__ == '__main__':
    main()
