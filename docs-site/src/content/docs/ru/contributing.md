---
title: Разработка и участие
description: Руководство разработчика для Sendspin Bluetooth Bridge
---

## Запуск локально

Требуется Docker и Docker Compose. Bluetooth-колонка должна быть **спарена с хостом** до запуска.

```bash
git clone https://github.com/trudenboy/sendspin-bt-bridge.git
cd sendspin-bt-bridge

# Собрать и запустить
docker compose up --build

# Просмотр логов
docker logs -f sendspin-client

# Веб UI
open http://localhost:8080
```

Запуск без Docker (требуются системные пакеты Bluetooth и аудио):

```bash
pip install -r requirements.txt
python -m sendspin_bridge
```

## Структура проекта

```
src/sendspin_bridge/  # Package entrypoint, bridge runtime, services и web API
bluetooth_manager.py  # BluetoothManager — BT подключения через bluetoothctl
config.py             # Конфигурация, shared lock, load_config()
state.py              # Общее runtime-состояние (список SendspinClient)

services/
  bridge_daemon.py    # BridgeDaemon — работает внутри subprocess; события потока, маршрутизация
  daemon_process.py   # Точка входа subprocess: читает args, запускает BridgeDaemon, шлёт JSON-статус
  bluetooth.py        # Async хелперы BT (D-Bus монитор)
  pulse.py            # PulseAudio хелперы (pulsectl + pactl): поиск синка, перемещение sink-inputs

routes/
  api.py              # Основные playback и громкость (6 маршрутов)
  api_bt.py           # Управление Bluetooth (9 маршрутов)
  api_ma.py           # Интеграция с Music Assistant (10 маршрутов)
  api_config.py       # Конфигурация (9 маршрутов)
  api_status.py       # Статус и диагностика (8 маршрутов)
  views.py            # Рендер HTML-страниц
  auth.py             # Опциональная парольная защита веб UI

entrypoint.sh         # Docker entrypoint: D-Bus, аудио инициализация
ha-addon/             # Home Assistant addon конфигурация
lxc/                  # LXC установочные скрипты (Proxmox и OpenWrt)
```

> **Архитектура**: каждая Bluetooth-колонка работает как изолированный asyncio-subprocess. aiosendspin 9 владеет Noise transport и постоянной identity, bridge декодирует FLAC в PCM, а GStreamer направляет звук через явный `pulsesink device=<bt_sink_name>`. PIN-сопряжение Sendspin опционально и по умолчанию выключено; Noise-шифрование остаётся включённым.

## Тестирование

Запустите `pytest` для автоматических юнит-тестов:

```bash
python3 -m pytest tests/ -v
```

Набор тестов содержит **959+ тестов** в 18 тест-файлах, покрывающих конфигурацию, маршрутизацию громкости, статус устройств, управление состоянием, аутентификацию, Ingress middleware, BT-сервисы, процесс демона, интеграцию с MA и кулдаун сканирования.

### Линтинг

```bash
ruff check .                    # Быстрый Python линтер
ruff format --check .           # Проверка форматирования кода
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
- [ ] `/api/status` возвращает корректный JSON
- [ ] `/api/config` GET возвращает текущую конфигурацию; POST с корректными данными сохраняет её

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
