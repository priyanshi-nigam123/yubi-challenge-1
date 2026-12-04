PY ?= python

.PHONY: run test stress docker

run:
	PYTHONPATH=src $(PY) -m bondengine.run

test:
	$(PY) -m pytest

stress:
	HYPOTHESIS_PROFILE=stress $(PY) -m pytest

docker:
	docker build -t yubi-bond-engine . && docker run --rm yubi-bond-engine
