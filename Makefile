# Common commands. `make help` lists them.
PY ?= .venv/bin/python
PLATFORM ?= web
PROFILE ?= mockbot
SUITE ?= smoke
SCENARIO ?= smoke
# macOS can mark .venv/*.pth files hidden, which Python then skips; this keeps imports working anyway.
export PYTHONPATH := src:.

.PHONY: help install browsers lint unit test smoke regression mockbot report load new-profile check-private docker coverage catalog audit

help:  ## show this help
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | sed -e 's/:.*## /: /'

install:  ## create .venv and install everything
	python3.12 -m venv .venv && $(PY) -m pip install -U pip && $(PY) -m pip install -e ".[dev,judge]"
	$(PY) -m pre_commit install

browsers:  ## download Playwright browsers (Chromium, Firefox, WebKit)
	$(PY) -m playwright install chromium firefox webkit

lint:  ## ruff + mypy
	$(PY) -m ruff check src mockbot tests framework_tests && $(PY) -m mypy src mockbot

unit:  ## framework unit tests
	$(PY) -m pytest framework_tests -q

test:  ## run a suite: make test PLATFORM=api SUITE=regression PROFILE=mockbot
	$(PY) -m chatqa.cli run --platform $(PLATFORM) --profile $(PROFILE) --suite $(SUITE)

smoke:  ## smoke on web and api
	$(MAKE) test PLATFORM=web SUITE=smoke && $(MAKE) test PLATFORM=api SUITE=smoke

regression:  ## full regression on web and api
	$(MAKE) test PLATFORM=web SUITE=regression && $(MAKE) test PLATFORM=api SUITE=regression

mockbot:  ## start the mock bot on http://127.0.0.1:8765
	$(PY) -m mockbot

report:  ## open the Allure report
	allure serve allure-results

load:  ## k6 load test: make load SCENARIO=load
	k6 run -e SCENARIO=$(SCENARIO) perf/k6/chat_load.js

new-profile:  ## new private profile: make new-profile NAME=mybot
	$(PY) -m chatqa.cli new-profile $(NAME)

coverage:  ## requirements + OWASP coverage report: make coverage PROFILE=mockbot
	$(PY) -m chatqa.cli coverage --profile $(PROFILE)

catalog:  ## export all test cases to CSV + Markdown
	$(PY) -m chatqa.cli catalog --profile $(PROFILE)

audit:  ## audit real conversations: make audit FILE=transcripts.jsonl
	$(PY) -m chatqa.cli audit $(or $(FILE),examples/transcripts_sample.jsonl) --profile $(PROFILE)

check-private:  ## scan tracked files for private data
	git ls-files | xargs $(PY) -m chatqa.tools.private_guard

docker:  ## run the web smoke suite in Docker
	docker compose run --rm tests
