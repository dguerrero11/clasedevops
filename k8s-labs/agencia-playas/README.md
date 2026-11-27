# Lab — Agencia de viajes "Playas de México"

Segundo ejemplo del ciclo GitOps completo, con lo que el `page-demo` de la
clase 4 no tiene: **una base de datos**.

El `page-demo` es un nginx con un `index.html`. No tiene estado, no tiene
credenciales y no depende de nadie, así que varias piezas del curso quedan sin
mostrar. Esta agencia las usa todas:

| Pieza | Dónde aparece aquí | Clase |
|---|---|---|
| ConfigMap | host y nombre de la base, en claro y en Git | 1 |
| Secret | usuario y contraseña, **fuera de Git** | 1 |
| StatefulSet + PVC | PostgreSQL con `nfs-csi` | 2 |
| Service headless | DNS estable `postgres-0.agencia-db` | 2 |
| initContainer | la API espera a que la base responda | 1 |
| readiness vs liveness | `/health` consulta la base, `/ping` no | 1 |
| Tekton + Kaniko | construye la API desde este repo | 4 |
| ArgoCD | despliega solo los `app-*.yaml` | 4 |
| Digest inmutable | el ejercicio 5 | 6 |

---

## La aplicación

Una API en Flask que lee 12 destinos de playa de PostgreSQL y los muestra
ordenados por precio. Pacífico, Caribe y Golfo de California, de Loreto a
Tulum, con precio por noche en pesos y noches mínimas.

```
GET /                 portada con las tarjetas de destinos
GET /api/destinos     el mismo listado en JSON
GET /health           readiness: consulta la base de verdad
GET /ping             liveness: responde sin tocar la base
```

Lo importante del código: **ningún dato de conexión está escrito en él**. Todo
sale del entorno, que a su vez sale del ConfigMap y del Secret.

```
agencia-playas/
├── api/                      app.py, requirements.txt, Dockerfile
├── db/01-schema.sql          el SQL legible (el ConfigMap lo lleva embebido)
├── app-*.yaml                los 7 manifiestos que vigila ArgoCD
├── ci-*.yaml                 Tasks, Pipeline y PipelineRun, se aplican a mano
└── argocd-application.yaml   la Application

El prefijo dice de quién es cada archivo: ArgoCD toma solo los app-*.yaml,
vía directory.include, y los ci-*.yaml los aplicas tú con kubectl.
```

---

## 1 · Explicamos (20 min, sin teclado)

Tres preguntas antes de instalar nada:

1. **¿Por qué la base es un StatefulSet y la API un Deployment?** Porque la API
   es intercambiable y la base no. Si borras un pod de la API, cualquier otro
   atiende. Si borras la base, los datos tienen que seguir ahí.

2. **¿Por qué el Secret no está en Git si todo lo demás sí?** Porque Git es
   público y un Secret de Kubernetes es base64, no cifrado. El ConfigMap y el
   Secret se ven idénticos en el YAML y van a lugares distintos: esa es la
   lección.

3. **¿Por qué `/health` consulta la base y `/ping` no?** Dibújalo: si la
   liveness dependiera de la base, una caída de la base reiniciaría todos los
   pods de la API en bucle. Dos incidentes en lugar de uno.

---

## 2 · Instalamos (35 min)

**El Secret, primero y a mano.** No está en Git, así que nada lo crea por ti:

```bash
kubectl create namespace agencia

kubectl create secret generic agencia-db-secret \
  --from-literal=PGUSER=agencia_app \
  --from-literal=PGPASSWORD="$(openssl rand -base64 18)" \
  -n agencia
```

**Los Tasks y el Pipeline de Tekton**, que ArgoCD no gestiona:

```bash
kubectl apply -f ci-01-task-git-clone.yaml \
              -f ci-02-task-build-push.yaml \
              -f ci-03-pipeline.yaml

tkn task list -n tekton-pipelines
```

**La primera imagen.** Usa el mismo Secret `docker-credentials` de la clase 4:

```bash
kubectl create -f ci-04-pipelinerun.yaml
tkn pipelinerun logs --last -f -n tekton-pipelines
```

Al terminar, apunta el digest que imprime Kaniko. Lo vas a necesitar en el
ejercicio 5.

**ArgoCD, que hace el resto:**

```bash
kubectl apply -f argocd-application.yaml
argocd app get agencia-playas --refresh
kubectl get pods -n agencia -w
```

El orden en que arrancan las cosas se ve solo: primero `postgres-0`, después
el initContainer `espera-db` de la API, y solo entonces los dos pods de
`agencia-api` pasan a `Running`.

---

## 3 · Ejecutamos (45 min)

```bash
curl -s http://192.168.109.142:31090/health | python3 -m json.tool
curl -s http://192.168.109.142:31090/api/destinos | python3 -m json.tool | head -30
```

Y la portada en el navegador: **http://192.168.109.142:31090**

El pie de la página dice qué pod la sirvió. Recarga varias veces y verás
alternar los dos.

Consultar la base directamente:

```bash
kubectl -n agencia exec -it postgres-0 -- \
  psql -U agencia_app -d agencia -c "SELECT * FROM paquetes_semana;"
```

---

## Ejercicios · predice, aplica, explica

Escribe tu predicción **antes** de correr cada uno.

### 1 · Tira la base, no la API

```bash
kubectl -n agencia scale statefulset postgres --replicas=0
kubectl -n agencia get pods
curl -s -o /dev/null -w "%{http_code}\n" http://192.168.109.142:31090/health
```

❓ ¿Los pods de la API se reinician o solo salen del Service? ¿Qué código HTTP
da `/health` y qué da `/ping`? Mira `READY` en `get pods`: ¿cuántos de 1? Ahora
explica por qué la portada da error 500 pero el pod **no** está en
`CrashLoopBackOff`.

Regrésala con `--replicas=1` y cronometra cuánto tarda en volver a `READY 1/1`.

### 2 · Borra el pod de la base

```bash
kubectl -n agencia delete pod postgres-0
kubectl -n agencia get pvc
kubectl -n agencia exec -it postgres-0 -- psql -U agencia_app -d agencia -c "SELECT count(*) FROM destinos;"
```

❓ ¿Siguen los 12 destinos? ¿Qué objeto sobrevivió y por qué el PVC no se borró
con el pod? Compáralo con lo que pasaría si la base fuera un Deployment con
`emptyDir`.

### 3 · Cambia el SQL de arranque

Edita `app-03-postgres-init-configmap.yaml`, agrega un destino nuevo, commit y
push.

```bash
argocd app get agencia-playas --refresh
kubectl -n agencia exec -it postgres-0 -- psql -U agencia_app -d agencia -c "SELECT count(*) FROM destinos;"
```

❓ ArgoCD dice `Synced` y el ConfigMap en el cluster sí tiene el destino nuevo.
¿Por qué la tabla sigue con 12? ¿Qué tendrías que borrar para que se aplicara,
y por qué eso es inaceptable en producción? Esta es la razón por la que existen
las herramientas de migración de esquema.

### 4 · Rompe el Secret

```bash
kubectl -n agencia delete secret agencia-db-secret
kubectl -n agencia rollout restart deployment agencia-api
kubectl -n agencia get pods
kubectl -n agencia describe pod -l app=agencia-api | tail -20
```

❓ ¿En qué estado quedan los pods y cuál es el mensaje exacto? ¿Por qué ArgoCD
sigue diciendo `Synced` aunque la aplicación esté caída? Vuelve a crearlo con
el comando de la sección 2 y explica por qué la contraseña **nueva** no
funciona contra la base ya inicializada.

### 5 · Fija el digest

Toma el digest del PipelineRun y cámbialo en `app-06-api-deployment.yaml`:

```yaml
image: guerrero11dan/agencia-playas-api@sha256:...
```

```bash
git commit -am "agencia: fijar la API por digest" && git push
kubectl -n agencia get pods -o custom-columns=\
NODO:.spec.nodeName,IMG:.status.containerStatuses[0].imageID
```

❓ Ahora vuelve a correr el PipelineRun sobre el mismo tag `:v1` y mira los
pods. ¿Cambió algo? Compara con lo que pasaba antes de fijar el digest. Es el
cierre de la clase 6 con esta aplicación.

---

## Notas para el instructor

**PostgreSQL sobre NFS no es una buena idea en producción.** Aquí funciona para
clase, pero un motor de base de datos quiere almacenamiento de bloque: NFS
tiene semánticas de bloqueo y de `fsync` que pueden corromper datos bajo carga.
Dilo en voz alta cuando aparezca el PVC — es más honesto que dejarlo pasar, y
es una buena puerta de entrada a hablar de qué `StorageClass` merece cada carga
de trabajo.

**`PGDATA` apunta a un subdirectorio** (`/var/lib/postgresql/data/pgdata`) a
propósito: si apunta a la raíz del montaje NFS, Postgres se queja de que el
directorio no está vacío y no arranca.

**El clúster necesita una sola StorageClass marcada `default`.** Con dos, el
`volumeClaimTemplate` del workspace de Tekton deja de ser predecible.

**Puertos usados:** este lab toma el `31090`. El `page-demo` de la clase 4 usa
el `31080`, así que los dos pueden estar arriba a la vez y se pueden comparar
en vivo.

**Limpieza:**

```bash
kubectl delete -f argocd-application.yaml
kubectl delete namespace agencia
kubectl -n tekton-pipelines delete task agencia-git-clone agencia-build-push
kubectl -n tekton-pipelines delete pipeline agencia-build
```

El `delete namespace` se lleva también los PVC, así que los datos se van. Es lo
que quieres entre grupos.
