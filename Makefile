ifeq ($(OS),Windows_NT)
PYTHON ?= python
else
PYTHON ?= python3
endif

.PHONY: help test demo reproduce ai isolated coverage overnight dashboard
help:
	@echo make reproduce  - show the Java bug without changing the example
	@echo make demo       - repair the bug offline using test-guided search
	@echo make ai         - repair with model-assisted testing and development
	@echo make isolated   - run the offline repair in Docker
	@echo make coverage   - add a shift-duration test without a developer
	@echo make overnight  - use Codex and Docker to repair an overnight shift
	@echo make test       - run the offline test suite
	@echo make dashboard  - open the local run server on port 8765

reproduce demo ai dashboard:
	$(PYTHON) -m branchcrew $@

isolated:
	$(PYTHON) -m branchcrew demo --runner docker

coverage:
	$(PYTHON) -m branchcrew demo --project examples/shifts --ticket tickets/shifts-coverage.json --held-out evaluation/shifts/DaytimeTest.java

overnight:
	$(PYTHON) -m branchcrew ai --project examples/shifts --ticket tickets/shifts-overnight.json --held-out evaluation/shifts/OvernightTest.java

test:
	$(PYTHON) -m unittest discover -s tests -b -v
