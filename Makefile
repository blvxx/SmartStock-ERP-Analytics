.PHONY: install generate run test app
install:
	pip install -r requirements.txt
	pip install -e .
generate:
	python -m smartstock.cli generate
run:
	python -m smartstock.cli run
test:
	pytest -q
app:
	streamlit run app.py
