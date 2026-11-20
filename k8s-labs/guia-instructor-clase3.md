# Guía del Instructor — Kubernetes Bootcamp Clase 3
## Observabilidad: node-exporter, kube-state-metrics, Prometheus, Loki, Promtail, Tempo y Grafana

> **Prerequisitos de clase:**
> - Clase 2 completada (PV, PVC, StorageClass `nfs-csi`, StatefulSet, DaemonSet)
> - Cluster funcionando: master01 + 3 workers
> - StorageClass `nfs-csi` instalada (lab 11) y NFS 192.168.109.210 accesible
> - Presentación: [`clase3-monitoring-presentacion.html`](clase3-monitoring-presentacion.html)
> - Archivos: [`monitoring/`](monitoring/) (`README.md` y `README-loki-tempo.md`)

---

## Preparación antes de clase

```bash
# En master01
cd /root/kubernetes && git pull
cd /root/kubernetes/k8s-labs/monitoring

kubectl get nodes -o wide            # 4 nodos Ready
kubectl get storageclass nfs-csi     # debe existir
showmount -e 192.168.109.210         # /srv/nfs/k8s 192.168.109.0/24
```

---

## El stack completo

```
            RECOLECTAN                     GUARDAN                 MUESTRAN
  ┌──────────────────────────┐
  │ node-exporter (DaemonSet)│──scrape──┐
  │ kube-state-metrics (Dep) │──scrape──┼──► Prometheus :30900 ──┐
  └──────────────────────────┘          │    (PVC nfs-csi 5Gi)    │
  ┌──────────────────────────┐          │                         │
  │ promtail (DaemonSet)     │──push───────► Loki :3100 ──────────┼──► Grafana :30300
  └──────────────────────────┘               (PVC nfs-csi 5Gi)    │    datasources:
  ┌──────────────────────────┐                                    │    Prometheus·Loki·Tempo
  │ apps / Tekton (OTLP)     │──push───────► Tempo :3200/:4317 ───┘
  └──────────────────────────┘               (PVC nfs-csi 5Gi)
```

**Colores de la presentación:** verde = DaemonSet (1 por nodo), azul = Deployment.

---

## Orden de instalación — y por qué

| Paso | Componente | Archivos (`monitoring/`) | Tipo |
|------|------------|--------------------------|------|
| 0 | Namespace | `namespace.yaml` | Namespace (PodSecurity privileged) |
| 1 | node-exporter | `node-exporter-daemonset.yaml` | DaemonSet |
| 2 | kube-state-metrics | `kube-state-metrics-rbac.yaml` · `-deployment.yaml` · `-service.yaml` | Deployment |
| 3 | Prometheus | `prometheus-pvc.yaml` · `-configmap.yaml` · `-deployment.yaml` · `-service.yaml` | Deployment |
| 4 | Loki | `loki/loki-configmap.yaml` · `-pvc` · `-deployment` · `-service` | Deployment |
| 5 | Promtail | `promtail/promtail-rbac.yaml` · `-configmap` · `-daemonset` | DaemonSet |
| 6 | Tempo | `tempo/tempo-configmap.yaml` · `-pvc` · `-deployment` · `-service` | Deployment |
| 7 | Grafana | `grafana-datasources-provisioning.yaml` · `grafana-pvc.yaml` · `-deployment` · `-service` | Deployment |
| 8 | Verificar | Targets, Explore, Data sources | — |

**Las tres reglas que explican el orden:**

1. **Primero lo que se consume, después quien lo consume.** ConfigMaps, PVC y RBAC antes
   del Deployment que los usa; si falta uno, el Pod se queda en `ContainerCreating` o `Pending`.
2. **Primero los que producen datos, después los que los guardan.** Exportadores antes de
   Prometheus, para que al abrir *Targets* ya estén en UP.
3. **Grafana al final.** No guarda datos: consulta a Prometheus, Loki y Tempo. Instalado al
   final, sus tres datasources pasan el *Test* desde el primer arranque.

---

## Paso 0 — Namespace (2 min)

```bash
kubectl apply -f namespace.yaml
kubectl get namespace monitoring --show-labels | grep pod-security
```

**Qué explicar:** node-exporter usa `hostNetwork`, `hostPID` y `hostPath`; promtail monta
`/var/log` del nodo. Kubernetes 1.25+ los rechaza sin el nivel `privileged`. Por eso las
etiquetas van en el namespace desde el principio, no a mitad de la clase.

---

## Paso 1 — node-exporter: el hardware de cada nodo (8 min)

```bash
kubectl apply -f node-exporter-daemonset.yaml

kubectl get ds node-exporter -n monitoring          # DESIRED = nodos
kubectl get pods -n monitoring -l app=node-exporter -o wide

# Métricas directo en el nodo (hostNetwork: escucha en la IP del nodo)
curl -s http://192.168.109.142:9100/metrics | grep ^node_load1
```

**Conexión con la clase 2:** es un DaemonSet — un Pod por nodo, master incluido gracias a la
toleration `control-plane`. Si agregamos un worker, aparece un node-exporter solo.

---

## Paso 2 — kube-state-metrics: el estado de los objetos (8 min)

```bash
kubectl apply -f kube-state-metrics-rbac.yaml
kubectl apply -f kube-state-metrics-deployment.yaml
kubectl apply -f kube-state-metrics-service.yaml

kubectl get pods -n monitoring -l app=kube-state-metrics
kubectl run ksm-test --rm -it --restart=Never -n monitoring \
  --image=curlimages/curl -- \
  curl -s kube-state-metrics:8080/metrics | grep -m3 kube_deployment_status_replicas
```

**Qué explicar:**

| | node-exporter | kube-state-metrics |
|---|---|---|
| Responde | ¿cuánta CPU usa el nodo? | ¿cuántas réplicas están disponibles? |
| Lee | `/proc`, `/sys` del host | la API de Kubernetes (ClusterRole list/watch) |
| Métricas | `node_*` | `kube_*` |
| Tipo | DaemonSet | Deployment de 1 réplica |

---

## Paso 3 — Prometheus (12 min)

```bash
kubectl apply -f prometheus-pvc.yaml
kubectl get pvc prometheus-pvc -n monitoring          # Bound (nfs-csi crea el PV)

kubectl apply -f prometheus-configmap.yaml
kubectl apply -f prometheus-deployment.yaml           # SA + ClusterRole + Binding + Deployment
kubectl apply -f prometheus-service.yaml
kubectl rollout status deployment/prometheus -n monitoring
```

UI: `http://192.168.109.142:30900` → **Status → Targets**. Deben estar UP:
`prometheus`, `node-exporter` (uno por nodo), `kube-state-metrics`, `kubernetes-apiservers`,
`kubernetes-nodes`.

**Qué explicar:**
- **Descubrimiento de nodos:** el job `node-exporter` usa `kubernetes_sd_configs` con
  `role: node` y cambia el puerto 10250 del kubelet por el 9100. Ya no se editan IPs.
- **RBAC:** el ClusterRole incluye `nodes/metrics`; sin él, el job `kubernetes-nodes` da 403.
- **`strategy: Recreate`:** con un PVC RWO nunca debe haber dos Prometheus escribiendo el TSDB.
- **`--web.enable-remote-write-receiver`:** Tempo le enviará métricas en el paso 6.

Queries para mostrar:

```promql
up
100 - (avg by (node) (rate(node_cpu_seconds_total{mode="idle"}[5m])) * 100)
count(kube_pod_status_phase{phase="Running"})
kube_deployment_status_replicas_unavailable
```

---

## Paso 4 — Loki: dónde se guardan los logs (8 min)

```bash
cd /root/kubernetes/k8s-labs/monitoring
kubectl apply -f loki/loki-configmap.yaml
kubectl apply -f loki/loki-pvc.yaml
kubectl apply -f loki/loki-deployment.yaml
kubectl apply -f loki/loki-service.yaml

kubectl get pods -n monitoring -l app=loki          # ~30 s hasta Ready
kubectl logs -n monitoring deployment/loki --tail=5
```

**Si hay `permission denied`:** descomentar el `initContainer` de `loki-deployment.yaml`
(hace `chown 10001` solo sobre `/loki`) y volver a aplicar.

---

## Paso 5 — Promtail: quién recolecta los logs (8 min)

```bash
kubectl apply -f promtail/promtail-rbac.yaml
kubectl apply -f promtail/promtail-configmap.yaml
kubectl apply -f promtail/promtail-daemonset.yaml

kubectl get pods -n monitoring -l app=promtail -o wide     # 1 por nodo
kubectl logs -n monitoring daemonset/promtail --tail=20   # "Successfully sent batch"
```

**Qué explicar:** mismo patrón que node-exporter — los logs viven en el disco de cada nodo
(`/var/log/pods`), así que el recolector tiene que ser un DaemonSet.

---

## Paso 6 — Tempo: trazas distribuidas (8 min)

```bash
kubectl apply -f tempo/tempo-configmap.yaml
kubectl apply -f tempo/tempo-pvc.yaml
kubectl apply -f tempo/tempo-deployment.yaml
kubectl apply -f tempo/tempo-service.yaml

kubectl get pods -n monitoring -l app=tempo
kubectl logs -n monitoring deployment/tempo --tail=5
```

**Puertos de entrada:** OTLP gRPC `4317`, OTLP HTTP `4318`, Jaeger `14268`/`14250`,
Zipkin `9411`. Consulta: `3200`.

---

## Paso 7 — Grafana con sus tres datasources (10 min)

```bash
kubectl apply -f grafana-datasources-provisioning.yaml   # ANTES del Deployment
kubectl apply -f grafana-pvc.yaml
kubectl apply -f grafana-deployment.yaml                 # ya monta los datasources
kubectl apply -f grafana-service.yaml
kubectl rollout status deployment/grafana -n monitoring
```

UI: `http://192.168.109.142:30300` — usuario `admin`, contraseña en `grafana-deployment.yaml`
(`GF_SECURITY_ADMIN_PASSWORD`).

- **Connections → Data sources:** Prometheus, Loki y Tempo → **Test** en los tres.
- **Dashboards → Import → `1860`** (Node Exporter Full) → datasource Prometheus.
- **Explore → Loki:** `{namespace="monitoring"}`.

**Qué explicar:** el ConfigMap se monta como `optional: true` en
`/etc/grafana/provisioning/datasources`. Si Grafana ya existía, aplicar el ConfigMap y hacer
`kubectl rollout restart deployment/grafana -n monitoring`.

---

## Paso 8 — Verificación final (5 min)

```bash
kubectl get deploy,ds,pvc,svc -n monitoring
```

| Componente | Dónde mirar | Debe salir |
|------------|-------------|------------|
| node-exporter | `kubectl get ds -n monitoring` | 1 Pod por nodo |
| kube-state-metrics | Prometheus: `up{job="kube-state-metrics"}` | valor 1 |
| Prometheus | `:30900` → Status → Targets | todos UP |
| Loki + Promtail | Grafana Explore → Loki → `{namespace="monitoring"}` | líneas recientes |
| Tempo | traza de prueba (README-loki-tempo) → Explore → Tempo | traza `test-bootcamp` |
| Grafana | `:30300` → Data sources → Test | 3 en verde |

---

## Troubleshooting rápido

| Síntoma | Causa probable | Arreglo |
|---------|----------------|---------|
| node-exporter o promtail no crean Pods | namespace sin PodSecurity privileged | `kubectl apply -f namespace.yaml` |
| PVC en `Pending` | NFS CSI no instalado o NFS caído | `kubectl get pods -n kube-system \| grep nfs`, `showmount -e 192.168.109.210` |
| Target `kubernetes-nodes` en 403 | ClusterRole sin `nodes/metrics` | re-aplicar `prometheus-deployment.yaml` |
| Loki/Tempo `permission denied` | UID 10001 sin permisos en el subdirectorio NFS | descomentar el `initContainer` del Deployment |
| Grafana sin Loki/Tempo | ConfigMap aplicado después de Grafana | `kubectl rollout restart deployment/grafana -n monitoring` |
| Logs de Tempo: error en remote write | Prometheus sin `--web.enable-remote-write-receiver` | re-aplicar `prometheus-deployment.yaml` |

---

## Extra — Dashboards de ArgoCD y Tekton

`monitoring/grafana-dashboards-argocd-tekton.yaml` trae dos dashboards como ConfigMaps.
Es para la clase 4 (GitOps); sus instrucciones de montaje están al final del archivo.

---

## Limpieza

```bash
kubectl delete namespace monitoring
# Los PV dinámicos de nfs-csi se borran según la reclaimPolicy de la StorageClass
kubectl get pv | grep monitoring
```

---

## Cambios respecto a la versión anterior de los archivos

- `namespace.yaml` (nuevo): el namespace se crea con PodSecurity `privileged` desde el inicio.
- `prometheus-configmap.yaml`: node-exporter por descubrimiento de nodos — ya no se editan IPs.
- `prometheus-deployment.yaml`: permiso `nodes/metrics`, `--web.enable-remote-write-receiver`
  y `strategy: Recreate`.
- `grafana-deployment.yaml`: monta `grafana-datasources` desde el arranque y usa `Recreate`.
- `loki/` y `tempo/`: `strategy: Recreate` (PVC RWO en NFS).
- `grafana-datasources-provisioning.yaml` y `README-loki-tempo.md`: ya no hace falta `kubectl patch`.
