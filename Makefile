PYTHON ?= python3
TOOL := bin/couchduet

.PHONY: lint test integration check compare

lint:
	$(PYTHON) -m py_compile $(TOOL) tests/*.py
	$(PYTHON) $(TOOL) --version
	$(PYTHON) $(TOOL) --help >/dev/null

test:
	$(PYTHON) -m unittest discover -s tests -v

integration:
	$(PYTHON) tests/integration.py

compare:
	$(PYTHON) tests/compare_replicator.py

check: lint test integration
