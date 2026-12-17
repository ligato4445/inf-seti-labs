# Лабораторная № 3 — компьютерное зрение

Веб-приложение принимает фото и показывает названия найденных объектов и уверенность модели. FastAPI получает файл из HTML-формы, отправляет его в Roboflow Serverless Cloud API (YOLOv8 Nano, `coco/3`) и подставляет результат в страницу.

- `main.py` — загрузка фото, обращение к облаку и обработка результата.
- `index.html` — форма загрузки и страница результата.

## Запуск

Из этой папки скопируйте `.env.example` в `.env` и укажите свой [ключ Roboflow](https://docs.roboflow.com/reference/authentication/authentication/find-your-roboflow-api-key) в `ROBOFLOW_API_KEY`. Compose читает `.env` при запуске. Храните заполненный файл локально.

```bash
docker compose up -d --build
```

Откройте [http://127.0.0.1:8093](http://127.0.0.1:8093) и загрузите JPEG, PNG или WebP до 10 МБ. Для демонстрации подойдёт `evidence/chelsea.png`, фото Stefan van der Walt ([CC0](https://scikit-image.org/docs/stable/api/skimage.data.html#skimage.data.chelsea)). Облачный сервис получает изображение после нажатия «Распознать объекты».

## Проверка

```bash
docker compose run --rm -v "$PWD/test_app.py:/app/test_app.py:ro" vision python -m unittest -v test_app
```

Тесты проверяют страницу, загрузку файла и ответы приложения с подменой запроса к Roboflow. Реальный облачный запрос требует действующего ключа Roboflow. Результат описан в [общем отчёте](../Общий_отчёт_ЛР1-4.docx).

[Документация Roboflow Serverless Cloud API](https://docs.roboflow.com/deployment/roboflow-cloud/serverless-api).
