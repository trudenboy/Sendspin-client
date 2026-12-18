---
title: Разработка и участие
description: Руководство разработчика для Sendspin Bluetooth Bridge
---

## Локальная разработка

В корне репозитория используйте Python 3.13+, uv и Node.js 22.12+ с npm. Соберите интерфейс до запуска деморежима. Порт 8080 должен быть свободен.

```bash
uv sync --frozen --extra dev
(cd ui && npm ci && npm run build)
CONFIG_DIR="$(mktemp -d)" WEB_HOST=127.0.0.1 DEMO_MODE=true uv run --frozen python -m sendspin_bridge
```

Откройте `http://127.0.0.1:8080/`. Изучите [схему процессов](/sendspin-bt-bridge/ru/architecture/) и [API](/sendspin-bt-bridge/ru/api/). Демоданные подходят для проверки интерфейса. Сопряжение, звук и кнопки проверяйте на реальных устройствах.

## Проверки

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy --config-file pyproject.toml src/sendspin_bridge/
uv run python -m pytest tests/ -q
(cd ui && npm run check:api && npm run check:locales && npm test)
(cd docs-site && npm ci && npm run build)
```

### Чеклист ручного тестирования

Используйте этот чеклист при тестировании изменений:

- [ ] Контейнер запускается без ошибок (`docker logs -f sendspin-client`)
- [ ] Веб UI загружается на `http://localhost:8080`
- [ ] Bluetooth-устройство подключается и отображается в веб UI
- [ ] Music Assistant определяет плеер
- [ ] Аудио воспроизводится через Bluetooth-колонку
- [ ] Слайдер громкости в веб UI изменяет громкость колонки
- [ ] Авто-переподключение срабатывает после отключения колонки (~10 с)
- [ ] Изменения конфигурации через веб UI сохраняются после перезапуска контейнера
- [ ] `/api/v1/status` возвращает корректный JSON
- [ ] `/api/v1/config` GET возвращает текущую конфигурацию; PUT с корректными данными сохраняет её

При изменениях HA аддона — дополнительно протестируйте через локальный репозиторий аддонов HA.

## Стратегия веток

- `main` — последний стабильный релиз (`X.Y.Z`) и витрина репозитория HA add-on (`ha-addon/`, `ha-addon-rc/`, `ha-addon-beta/`)
- `bugfix` — исправления ошибок и безопасности (`X.Y.(Z+1)`) для текущей стабильной минорной серии; выпускаются через merge `bugfix → main`
- `rc` — предрелизная стабилизация v3 (`X.Y.Z-rc.N`) под стабильный Music Assistant `2.11.x`
- `beta` — экспериментальные и новые функции (`X.Y.Z-beta.N`) на базе ветки `beta`/`dev` Music Assistant
- Тематические ветки — ответвляются от целевой ветки (`bugfix`, `rc` или `beta`) как `fix/<описание>` или `feat/<описание>` и направляются PR в неё же

## Сообщение об ошибке

Откройте [issue на GitHub](https://github.com/trudenboy/sendspin-bt-bridge/issues). Укажите:

- Метод деплоя (Docker / HA Addon / Proxmox LXC)
- Релевантный вывод лога
- ОС хоста, аудиосистему (PipeWire или PulseAudio), модель Bluetooth-адаптера
- Шаги воспроизведения

## CI/CD

Изменение `VERSION` в `main` (`X.Y.Z`, включая патч-релизы из `bugfix`), `rc` (`X.Y.Z-rc.N`) или `beta` (`X.Y.Z-beta.N`) автоматически:

1. Проверяет соответствие ветки и формата версии, запускает lint + pytest и ставит тег `v{version}`
2. Собирает multi-platform Docker-образы (`linux/amd64`, `linux/arm64`, а для stable также `linux/arm/v7`) и публикует в `ghcr.io/trudenboy/sendspin-bt-bridge`
3. Синхронизирует `ha-addon/`, `ha-addon-rc/` и `ha-addon-beta/` на `main` и публикует GitHub Release / prerelease tarball

## Attribution

Проект вырос из [loryanstrant/Sendspin-client](https://github.com/loryanstrant/Sendspin-client). Благодарность команде [Music Assistant](https://www.music-assistant.io/) за протокол Sendspin и CLI.

## Дополнительные материалы

- [Архитектура](/sendspin-bt-bridge/architecture/) — процессная модель, IPC-протокол, маршрутизация звука, автомат состояний Bluetooth, интеграция с MA, аутентификация и graceful degradation
- [docs/history/v1-v2.0.ru.md](https://github.com/trudenboy/sendspin-bt-bridge/blob/main/docs/history/v1-v2.0.ru.md) — история эволюции проекта (v1 → v2, ключевые архитектурные решения)
- [CHANGELOG.md](https://github.com/trudenboy/sendspin-bt-bridge/blob/main/CHANGELOG.md) — полная история версий
