.PHONY: venv run traffic provision-dd export-dd
.PHONY: replay-webhooks

VENV?=.venv

ifeq ($(OS),Windows_NT)
	PY?=$(VENV)/Scripts/python.exe
	PIP?=$(VENV)/Scripts/pip.exe
	DDTRACE_RUN?=$(VENV)/Scripts/ddtrace-run.exe
else
	PY?=$(VENV)/bin/python
	PIP?=$(VENV)/bin/pip
	DDTRACE_RUN?=$(VENV)/bin/ddtrace-run
endif

venv:
ifeq ($(OS),Windows_NT)
	py -3.11 -m venv $(VENV)
else
	python3.11 -m venv $(VENV)
endif
	$(PIP) install -U pip
	$(PIP) install -r requirements.txt

run:
	$(DDTRACE_RUN) $(PY) -m uvicorn app.main:app --host 0.0.0.0 --port 8080

traffic:
	$(PY) scripts/traffic_generator.py --base-url $${APP_PUBLIC_URL:-http://localhost:8080}

provision-dd:
	$(PY) scripts/datadog_provision.py

export-dd:
	$(PY) scripts/datadog_export.py

replay-webhooks:
	$(PY) scripts/webhook_replayer.py --only-alerting
