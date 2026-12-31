ACTIVATE := . .venv/bin/activate
CURRENT_DIR := $(shell pwd)

define run_checks
	exit_code=0; \
	cd $1; \
	echo "Running poetry check"; \
	poetry check || exit_code=$$?;\
	echo "Running mypy"; \
	mypy . --exclude '/\.venv/' || exit_code=$$?; \
	echo "Running ruff"; \
	if [ "$1" = "." ]; then \
		ruff check . --extend-exclude port_ocean/cli/cookiecutter --extend-exclude integrations; \
	else \
		ruff check .; \
	fi || exit_code=$$?; \
	echo "Running black"; \
	black --check . || exit_code=$$?; \
	echo "Running yamllint"; \
	yamllint . || exit_code=$$?; \
	if [ $$exit_code -eq 1 ]; then \
		echo "\033[0;31mOne or more checks failed with exit code $$exit_code\033[0m"; \
	else \
		echo "\033[0;32mAll checks executed successfully.\033[0m"; \
	fi; \
	exit $$exit_code
endef


define install_poetry
	if ! command -v poetry &> /dev/null; then \
    	pip install --upgrade pip; \
		pip install 'poetry>=2.0.0,<3.0.0'; \
	else \
    	echo "Poetry is already installed."; \
	fi
endef

define install_precommit
	command pre-commit install
endef

define deactivate_virtualenv
    if [ -n "$$VIRTUAL_ENV" ]; then \
        unset VIRTUAL_ENV; \
        unset PYTHONHOME; \
        unset -f pydoc >/dev/null 2>&1; \
        OLD_PATH="$$PATH"; \
        PATH=$$(echo -n "$$PATH" | awk -v RS=: -v ORS=: '/\/virtualenv\/bin$$/ {next} {print}'); \
        export PATH; \
        hash -r; \
        echo "Deactivated the virtual environment."; \
    fi
endef

.SILENT: install install/all test/all smoke/clean smoke/clean-all smoke/run-all smoke/up smoke/down smoke/run smoke/list lint lint/fix build run new test test/watch clean bump/integrations bump/single-integration execute/all smoke/start-mock-api smoke/stop-mock-api


# Install dependencies
install:
	$(call deactivate_virtualenv) && \
	$(call install_poetry) && \
	poetry install --with dev --all-extras &&  \
	$(ACTIVATE) && \
	$(call install_precommit)

test/all: test
	$(ACTIVATE) && \
	for dir in $(wildcard $(CURDIR)/integrations/*); do \
		count=$$(find $$dir -type f -name '*.py' -not -path "*/venv/*" | wc -l); \
		if [ $$count -ne 0 ]; then \
			echo "Testing $$dir"; \
		  	cd $$dir; \
			$(MAKE) test || exit_code=$$?; \
			cd ../..; \
		fi; \
	done;


execute/all:
	# run script for all integrations (${SCRIPT_TO_RUN})
	for dir in $(wildcard $(CURDIR)/integrations/*); do \
		count=$$(find $$dir -type f -name '*.py' -not -path "*/venv/*" | wc -l); \
		if [ $$count -ne 0 ]; then \
			echo "Running '${SCRIPT_TO_RUN}' $$dir"; \
		  	cd $$dir; \
			${SCRIPT_TO_RUN} || exit_code=$$?; \
			cd ../..; \
		fi; \
	done;

install/all: install
	exit_code=0; \
	for dir in $(wildcard $(CURDIR)/integrations/*); do \
		count=$$(find $$dir -type f -name '*.py' -not -path "*/venv/*" | wc -l); \
		if [ $$count -ne 0 ]; then \
			echo "Installing $$dir"; \
		  	cd $$dir; \
			$(MAKE) install || exit_code=$$?; \
			cd ../..; \
		fi; \
    done; \
    if [ $$exit_code -ne 0 ]; then \
        exit 1; \
    fi

# Linting
lint:
	$(ACTIVATE) && \
	$(call run_checks,.)

lint/fix:
	$(ACTIVATE) && \
	black . && \
	ruff check --fix . --extend-exclude port_ocean/cli/cookiecutter --extend-exclude integrations

# Development commands
build:
	$(ACTIVATE) && poetry build

run: lint
	$(ACTIVATE) && poetry run ocean sail ./integrations/example

# Usage: make new (interactive)
#    or: make new NAME=acme-cloud DESCRIPTION="..." FULL_NAME="..." EMAIL=... [US_REGION=true] (no prompts)
new:
	$(ACTIVATE) && poetry run ocean new ./integrations --public \
		$(if $(NAME),-n "$(NAME)") \
		$(if $(DESCRIPTION),-d "$(DESCRIPTION)") \
		$(if $(FULL_NAME),-f "$(FULL_NAME)") \
		$(if $(EMAIL),-e "$(EMAIL)") \
		$(if $(filter true,$(US_REGION)),--us-region)

test:
	$(ACTIVATE) && pytest -m 'not smoke'

# Smoke configsets: port_ocean/tests/smoke/configsets/<CONFIGSET>.yaml
# Usage: make smoke/up CONFIGSET=resync | make smoke/run-all | make smoke/clean-all
CONFIGSET ?= resync

smoke/up:
	./scripts/smoke-integration.sh up $(CONFIGSET)

smoke/down:
	./scripts/smoke-integration.sh down $(CONFIGSET)

smoke/run:
	./scripts/smoke-integration.sh run $(CONFIGSET)

smoke/run-all:
	./scripts/smoke-integration.sh run-all

smoke/list:
	./scripts/smoke-integration.sh list

# Port-resource cleanup for the current SMOKE_TEST_SUFFIX (used by smoke-integration.sh).
smoke/clean:
	$(ACTIVATE) && SMOKE_TEST_SUFFIX=$${SMOKE_TEST_SUFFIX:-default_value} python ./scripts/clean-smoke-test.py

smoke/clean-all:
	./scripts/smoke-integration.sh clean-all

# Local Redis for live events + centralized rate limiter (local only).
# Then: eval "$$(./scripts/local-redis.sh env)"
redis/up:
	./scripts/local-redis.sh up

redis/down:
	./scripts/local-redis.sh down

redis/status:
	./scripts/local-redis.sh status

redis/env:
	@./scripts/local-redis.sh env

test/watch:
	$(ACTIVATE) && \
		pytest \
			--color=yes \
			-f

clean:
	@find . -name '.venv' -type d -exec rm -rf {} \;
	@find . -name '*.pyc' -exec rm -rf {} \;
	@find . -name '__pycache__' -exec rm -rf {} \;
	@find . -name 'Thumbs.db' -exec rm -rf {} \;
	@find . -name '*~' -exec rm -rf {} \;
	rm -rf .cache
	rm -rf build
	rm -rf dist
	rm -rf *.egg-info
	rm -rf htmlcov
	rm -rf .tox/
	rm -rf dist/

# make bump/integrations VERSION=0.3.2
bump/integrations:
	./scripts/bump-all.sh $(VERSION)

# make bump/single-integration INTEGRATION=aws
bump/single-integration:
	./scripts/bump-single-integration.sh -i $(INTEGRATION)

# run a mock port api server for perf / smoke tests
smoke/start-mock-api:
	$(ACTIVATE) && SMOKE_TEST_SUFFIX=$${SMOKE_TEST_SUFFIX:-default_value} python ./port_ocean/tests/helpers/fake_port_api.py &

smoke/stop-mock-api:
	ps aux | grep fake_port_api | egrep -v grep | awk '{print $$2};' | xargs kill -9

coverage:
	$(ACTIVATE) && \
	coverage combine coverage-merge && \
	coverage html && \
	coverage json

docker/build:
	docker build . -f ./integrations/_infra/Dockerfile.local --build-arg BUILD_CONTEXT=integrations/fake-integration -t ocean_local

docker/run:
	if [ -z "$(OCEAN_DOCKER_INTEGRATION_PATH)" ]; then \
		echo "OCEAN_DOCKER_INTEGRATION_PATH is not set"; \
		exit 1; \
	fi; \
	if [ ! -f "$(OCEAN_DOCKER_INTEGRATION_PATH)/.env" ]; then \
		echo "$(OCEAN_DOCKER_INTEGRATION_PATH)/.env does not exist"; \
		exit 1; \
	fi; \
	docker run -v $(CURRENT_DIR):/app -v ./integrations/_infra/hosts:/etc/hosts -e BUILD_CONTEXT=$(OCEAN_DOCKER_INTEGRATION_PATH) --memory 1gb --cpus 1 --env-file ./$(OCEAN_DOCKER_INTEGRATION_PATH)/.env -p '5678:5678' ocean_local
