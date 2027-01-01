.PHONY: install test evals run web docker tf-plan

install:
	python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt

test:
	python -m pytest -q

evals:
	python -m evals.run_evals

run:
	python -m meeting_action_agent.cli

web:
	adk web --session_service_uri sqlite:///data/sessions.db .

docker:
	docker build -t meeting-action-agent .

tf-plan:
	cd deploy/terraform && terraform init && terraform plan
