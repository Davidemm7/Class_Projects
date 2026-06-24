.PHONY: install dev run seed test lint fmt compose down smoke
install:
	pip install -r requirements.txt
dev:
	uvicorn app.main:app --reload --port 8000
run:
	uvicorn app.main:app --host 0.0.0.0 --port 8000
seed:
	python -m app.data.seed
test:
	pytest
lint:
	ruff check .
fmt:
	ruff check --fix .
compose:
	docker compose up --build
down:
	docker compose down -v
smoke:
	bash scripts/smoke.sh

# ---- local Kubernetes (minikube) ----
.PHONY: k8s-image k8s-local k8s-local-down k8s-urls
k8s-image:
	@eval $$(minikube docker-env) && docker build -t hr-hub:local .
k8s-local: k8s-image
	kubectl apply -k k8s/overlays/local
	kubectl -n hr-hub rollout status deployment/hr-hub-api --timeout=300s
k8s-urls:
	@echo "API:      kubectl -n hr-hub port-forward svc/hr-hub-api 8000:80"
	@echo "Grafana:  kubectl -n hr-hub port-forward svc/grafana 3000:3000  (admin/admin)"
	@echo "Promeths: kubectl -n hr-hub port-forward svc/prometheus 9090:9090"
k8s-local-down:
	kubectl delete -k k8s/overlays/local || true
