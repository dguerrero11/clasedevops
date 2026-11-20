# Clase 3 - Prometheus & Grafana: Monitoreo del Cluster

## Objetivo

Desplegar un stack de observabilidad de infraestructura completo en el namespace `monitoring`. Al terminar tendrás métricas de CPU, RAM y disco de cada nodo físico (Node Exporter), métricas del estado de objetos Kubernetes (kube-state-metrics), todo centralizado en Prometheus y visualizado con Grafana.

---

## Arquitectura

```
  Nodo Master          Nodo Worker-1        Nodo Worker-2
  :9100                :9100                :9100
  ┌──────────────┐     ┌──────────────┐     ┌──────────────┐
  │Node Exporter │     │Node Exporter │     │Node Exporter │
  │  (DaemonSet) │     │  (DaemonSet) │     │  (DaemonSet) │
  └──────┬───────┘     └──────┬───────┘     └──────┬───────┘
         │ hostNetwork        │ hostNetwork        │ hostNetwork
         └────────────────────┼────────────────────┘
                              │ scrape :9100
                    ┌─────────▼──────────┐
                    │     Prometheus     │  ◄── también scrape:
                    │  NodePort :30900   │       kube-state-metrics
                    │  PVC NFS 5Gi       │       kubernetes API
                    └─────────┬──────────┘
                              │ PromQL
                    ┌─────────▼──────────┐     ┌──────────────────┐
                    │      Grafana       │     │ kube-state-metrics│
                    │  NodePort :30300   │     │  Deployment :8080 │
                    │  PVC NFS 1Gi       │     │  RBAC ClusterRole │
                    └────────────────────┘     └──────────────────┘
```

---

## Pre-requisitos

- StorageClass `nfs-csi` disponible (lab 11)
- NFS server accesible desde los nodos

```bash
kubectl get storageclass nfs-csi
showmount -e 192.168.109.210
```

> El orden completo de la clase 3 (métricas + logs + trazas) está en
> [`../guia-instructor-clase3.md`](../guia-instructor-clase3.md). Este README cubre la parte de métricas.

---

## Paso 1 — Namespace (con PodSecurity privileged)

```bash
kubectl apply -f namespace.yaml
kubectl get namespace monitoring --show-labels
```

node-exporter (hostNetwork, hostPID, hostPath) y promtail (hostPath `/var/log`) necesitan
el nivel `privileged`. Ya no hay IPs que editar: Prometheus descubre los nodos solo
(`kubernetes_sd_configs` con `role: node`).

---

## Paso 2 — Aplicar en orden

```bash
# Exportadores: primero lo que Prometheus va a scrapear
kubectl apply -f node-exporter-daemonset.yaml
kubectl apply -f kube-state-metrics-rbac.yaml
kubectl apply -f kube-state-metrics-deployment.yaml
kubectl apply -f kube-state-metrics-service.yaml

# Prometheus: disco y configuración antes del Deployment
kubectl apply -f prometheus-pvc.yaml
kubectl apply -f prometheus-configmap.yaml
kubectl apply -f prometheus-deployment.yaml   # incluye SA + ClusterRole + Binding
kubectl apply -f prometheus-service.yaml

# Grafana: datasources antes del Deployment (lo monta desde el arranque)
kubectl apply -f grafana-datasources-provisioning.yaml
kubectl apply -f grafana-pvc.yaml
kubectl apply -f grafana-deployment.yaml
kubectl apply -f grafana-service.yaml
```

> `kubectl apply -f .` aplica los archivos en orden alfabético: `namespace.yaml` queda
> después de `grafana-*` y la primera pasada falla con "namespace not found".
> Si se usa, aplicar antes `namespace.yaml`.

---

## Paso 3 — Verificar

```bash
# Todo debe estar Running
kubectl get all -n monitoring

# PVCs deben estar Bound
kubectl get pvc -n monitoring

# Node Exporter: 1 pod por nodo
kubectl get pods -n monitoring -l app=node-exporter -o wide

# Probar que Node Exporter expone métricas
curl http://192.168.109.140:9100/metrics | head -20
```

---

## Acceso a las interfaces

### Prometheus UI
```
http://<IP-NODO>:30900
```
Ir a **Status → Targets** — todos deben estar **UP** (verde).

### Grafana UI
```
http://<IP-NODO>:30300
Usuario: admin
Password: Admin123!
```

**Datasources:** ya vienen provisionados desde `grafana-datasources-provisioning.yaml`
(Prometheus, Loki y Tempo). Connections → Data sources → Prometheus → **Test** → "Data source is working".
Loki y Tempo pasan el Test cuando estén instalados ([README-loki-tempo.md](README-loki-tempo.md)).

**Importar dashboard de nodos:**
1. Dashboards → Import → ID: `1860` → Load
2. Seleccionar datasource Prometheus → Import

---

## Queries PromQL útiles

```promql
# CPU idle por nodo
node_cpu_seconds_total{mode="idle"}

# % CPU USADO (la query útil)
100 - (avg by (instance) (rate(node_cpu_seconds_total{mode="idle"}[5m])) * 100)

# Memoria disponible en GB
node_memory_MemAvailable_bytes / 1024 / 1024 / 1024

# Pods corriendo ahora mismo
count(kube_pod_status_phase{phase="Running"})

# Deployments con réplicas no disponibles
kube_deployment_status_replicas_unavailable
```

---

## Troubleshooting

### Target DOWN en Prometheus

```bash
# Verificar que el pod del exporter está corriendo
kubectl get pods -n monitoring -l app=node-exporter

# Probar conectividad manual desde el master
curl http://<IP-NODO>:9100/metrics | head -5

# Si falla, revisar firewall en el nodo
ssh root@<IP-NODO> "firewall-cmd --list-ports"
ssh root@<IP-NODO> "firewall-cmd --add-port=9100/tcp --permanent && firewall-cmd --reload"
```

### PVC en estado Pending

```bash
kubectl describe pvc prometheus-pvc -n monitoring
showmount -e 192.168.109.210
kubectl get pods -n kube-system | grep nfs
```

### Grafana "Data source not working"

```bash
# URL correcta (interna al cluster):
#   http://prometheus.monitoring.svc:9090
# URL incorrecta:
#   http://localhost:9090
#   http://192.168.109.140:30900

# Probar desde dentro del pod de Grafana
kubectl exec -n monitoring deployment/grafana -- \
  wget -qO- http://prometheus.monitoring.svc:9090/-/healthy
```

### Error de permisos NFS en Grafana

```bash
# En el servidor NFS (UID 472 = proceso Grafana)
ssh root@192.168.109.210 "chown -R 472:472 /srv/nfs/k8s"
kubectl rollout restart deployment/grafana -n monitoring
```

### Reiniciar Prometheus tras cambio de ConfigMap

```bash
kubectl rollout restart deployment/prometheus -n monitoring
kubectl rollout status deployment/prometheus -n monitoring
```

---

## Limpieza

```bash
kubectl delete -f .
kubectl delete namespace monitoring
```

---

## Archivos

| Archivo | Recurso | Descripción |
|---------|---------|-------------|
| `namespace.yaml` | Namespace | `monitoring` con PodSecurity `privileged` — aplicar primero |
| `node-exporter-daemonset.yaml` | DaemonSet | Un pod por nodo, expone métricas del SO en :9100 |
| `kube-state-metrics-rbac.yaml` | SA + ClusterRole + CRB | Permisos para leer estado de objetos K8s |
| `kube-state-metrics-deployment.yaml` | Deployment | Métricas de pods, deployments, PVCs, etc. |
| `kube-state-metrics-service.yaml` | Service (headless) | Expone :8080 internamente |
| `prometheus-pvc.yaml` | PVC 5Gi RWO | Almacenamiento persistente en NFS |
| `prometheus-configmap.yaml` | ConfigMap | `prometheus.yml` — node-exporter por descubrimiento de nodos |
| `prometheus-deployment.yaml` | SA + ClusterRole + CRB + Deployment | Prometheus con RBAC para K8s SD |
| `prometheus-service.yaml` | Service NodePort | UI en :30900 |
| `grafana-datasources-provisioning.yaml` | ConfigMap | Datasources Prometheus + Loki + Tempo con correlaciones |
| `grafana-pvc.yaml` | PVC 1Gi RWO | Dashboards y datasources persistentes en NFS |
| `grafana-deployment.yaml` | Deployment | Grafana con fsGroup 472 para NFS; monta los datasources |
| `grafana-service.yaml` | Service NodePort | UI en :30300 |
