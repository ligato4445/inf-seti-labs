# Лабораторная работа № 4. Запуск приложения в Kubernetes

Веб-сервис FastAPI из первой работы запускается в двух Pod на одном узле локального кластера Minikube.

## Развёртывание

Выполни из папки этой лабораторной при запущенном Docker Desktop.

```sh
minikube start -p lab04 --driver=docker --keep-context
docker build -t cloud-lab4-web:1.0 .
minikube -p lab04 image load cloud-lab4-web:1.0
kubectl --context lab04 apply -f deployment.yaml -f service.yaml
kubectl --context lab04 rollout status deployment/lab04-web
kubectl --context lab04 get pods -l app=lab04-web
kubectl --context lab04 get service lab04-web
```

`apply` применяет конфигурацию Deployment и Service. `rollout status` ожидает готовности реплик. `get pods` показывает Pod приложения, а `get service` показывает его сетевой адрес и порт в кластере.

## Проверка и масштабирование

```sh
kubectl --context lab04 port-forward service/lab04-web 8094:80
```

Пока проброс работает, открой [localhost:8094](http://localhost:8094/). В ответе будет имя Pod. При удалении выбранного Pod нужно запустить проброс ещё раз.

В отдельном терминале можно показать масштабирование. `scale` меняет заданное число реплик, а `get deployment` показывает, сколько из них готовы.

```sh
kubectl --context lab04 scale deployment/lab04-web --replicas=3
kubectl --context lab04 rollout status deployment/lab04-web
kubectl --context lab04 get deployment lab04-web
kubectl --context lab04 scale deployment/lab04-web --replicas=2
```
