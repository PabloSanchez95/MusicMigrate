run:
	@echo "Running migration" 
	@test -n "$(COMMAND)" || (echo "Usage: make run COMMAND=library"; exit 2)
	@( \
		source venv/bin/activate; \
		python app.py $(COMMAND); \
	)

format:
	@venv/bin/black .

lint:
	@venv/bin/black --check .
	@venv/bin/flake8 .

test:
	@venv/bin/python -m unittest discover -s tests -v

setup: install
	@[ ! -f .env ] && cp .env.mock .env ||:;

install:
	@echo "Installing dependencies locally"
	@( \
		[ ! -d venv ] && python3 -m venv --copies venv ||:; \
		source venv/bin/activate; \
		pip install -qU pip; \
		pip install --no-cache-dir wheel; \
		pip install --no-cache-dir -r requirements-dev.txt; \
	)
