# Terraform

Pick the environment:

* **`local/`** — local **kind** cluster running `overlays/local` (no cloud).
* **`local-minikube/`** — same, but using **minikube** instead of kind.
* **`cloud/`** — **Scaleway**: provisions a managed cluster (+GPU pool) and
  deploys `overlays/cloud` (vLLM, Ingress, HPA) in one `terraform apply`.

In every case the `terraform` CLI runs **on your machine**; it connects to the
target cluster through that cluster's kubeconfig/context and then applies the
manifests. The simplest local path of all is a plain `kubectl apply -k k8s/overlays/local` (no Terraform).
