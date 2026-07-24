.PHONY: propagate validate test check

propagate:
	python scripts/propagate.py

validate:
	python scripts/validate_dataset.py

test:
	python -m pytest

check: propagate validate test
	git diff --exit-code
