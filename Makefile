PYTHON ?= python3

.PHONY: test audit check
test:
	$(PYTHON) -B -m unittest discover -v

audit:
	$(PYTHON) -B -m aura audit evidence/pcm examples/pcm --rerun-trusted-code
	$(PYTHON) -B -m aura audit evidence/review_metrics examples/review_metrics --rerun-trusted-code

check: test audit capture lab

.PHONY: native
native:
	$(PYTHON) -B -m aura c-check examples/pcm24_c evidence/pcm24_c/candidate/pcm24.c --compiler gcc --builder pcm-worker --reviewer audio-qa --trusted-code --sanitize

.PHONY: capture
capture:
	$(PYTHON) -B -m aura audit evidence/capture_recovery examples/capture_recovery --rerun-trusted-code
	$(PYTHON) -B -m aura audit evidence/capture_revalidated examples/capture_recovery --rerun-trusted-code

.PHONY: lab
lab:
	$(PYTHON) -B -m aura audit evidence/lab examples/lab --rerun-trusted-code
	$(PYTHON) -B -m doctest evidence/lab/candidate/heat_rod.py
	$(PYTHON) -B tools/heat_study.py
