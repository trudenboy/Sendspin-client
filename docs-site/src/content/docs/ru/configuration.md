---
title: Настройка
description: Подключение Music Assistant, переход на схему 6, параметры плееров, доступа и дополнительных сервисов.
---

## Первый запуск

1. В разделе **Настройки → Общие** задайте имя моста и часовой пояс. Включите **Показывать технические подробности** для доступа к адресам и расширенным параметрам.
2. В разделе **Настройки → Music Assistant** найдите сервер или выберите его вручную. В поле хоста Sendspin укажите имя или IP, например `ma.local`. Для веб-адреса Music Assistant нужны схема и веб-порт, например `http://ma.local:8095`. У Sendspin собственный порт, обычно `8927`.
3. При входе через Home Assistant завершите авторизацию и введите второй фактор, если он запрошен. Также доступны учётная запись Music Assistant и долгосрочный токен из профиля Music Assistant. После входа проверьте статус **Аккаунт Music Assistant**. [Ошибки OAuth](/sendspin-bt-bridge/ru/troubleshooting/).
4. [Добавьте плеер или источник](/sendspin-bt-bridge/ru/devices/). Отдельно проверьте аудиоканал. Сохраните изменения и перезапустите мост, если он предложит это сделать.

![Общие настройки и разделы](/sendspin-bt-bridge/screenshots/v3/ru-settings.png)

## Обновление с 2.77.x

Перед обновлением сохраните копию каталога конфигурации. Мост автоматически переводит схему 5 в схему 6 и пытается сохранить исходный файл как `config.v5.bak.json`. Ограничьте доступ к копии, в ней могут быть пароли и токены. Если миграция не удалась, сохраните оригинал и следуйте подсказке восстановления. Экспорт в **Настройки → Резервная копия** исключает секреты. Для полного восстановления храните отдельную защищённую копию.

## Звук и доступ

- **Источник звука** включает захват и сопряжение с Music Assistant. Выберите плеер назначения или передайте выбор Music Assistant.
- **Звук** задаёт общие параметры воспроизведения. Поведение в простое, ожидание, удержание выхода после остановки, формат и задержку настройте в карточке плеера. Раздел **Синхронизация моста** содержит экспериментальные параметры. [Руководство по калибровке](/sendspin-bt-bridge/ru/group-sync-tuning/).
- В разделе **Home Assistant** настройте интеграцию и назначьте помещения. Раздел **Безопасность** управляет локальным входом, сеансами, доверенными прокси и токенами моста. Ограничьте сетевой доступ к прямому веб-порту.
- В разделе **MCP и AI-агенты** два независимых переключателя. С версии 3.5.1 оба включены при новой установке. Обновление сохраняет настройки. При отключённой авторизации MCP разрешает чтение без токена. Ассистент поддерживает Home Assistant AI и серверы с API OpenAI. Проверьте, какие данные получит выбранный провайдер. Экспорт запроса работает без обращения к модели. Мастер MCP использует `/mcp` и токены с ограниченными правами. Для статуса и журналов достаточно чтения. Неиспользуемые токены можно отозвать здесь.

![Настройки MCP и AI](/sendspin-bt-bridge/screenshots/v3/ru-mcp.png)

## Параметры аддона Home Assistant

Вкладка **Configuration** в Home Assistant содержит только параметры запуска аддона. Порт Ingress назначает Supervisor.

Откройте **Настройки → Аддоны → Sendspin Bluetooth Bridge → Configuration**.

Основные поля аддона:

| Параметр | Назначение |
|---|---|
| **sendspin_server** | Хост/IP Music Assistant (без префикса схемы, без порта, без пути — просто `192.168.1.11` или `ma.local`), или `auto` для mDNS |
| **sendspin_port** | Порт Sendspin WebSocket — по умолчанию `8927`, совпадает с дефолтом провайдера Sendspin в Music Assistant. Старые конфиги с `9000` продолжают работать: бридж пробует настроенный порт и автоматически переключается, если он закрыт |
| **base_listen_port** | Стартовый порт для автоматически назначаемых listener'ов устройств |
| **bridge_name** | Необязательная метка экземпляра bridge |
| **tz** | Часовой пояс IANA |
| **log_level** | Базовый уровень логирования |

Настраивайте колонки, адаптеры, звук и доступ к Music Assistant в веб-интерфейсе моста. Эти настройки сохраняются в `config.json` и остаются в силе после перезапуска аддона.

Что важно для addon-режима:

- auth в Home Assistant / Ingress всегда принудительно включена;
- пользовательский `web_port` в addon-режиме игнорируется — Supervisor назначает ingress-порт динамически (`ingress_port: 0`); параллельный прямой listener bridge сейчас не открывает;
- silent bootstrap токена HA для Music Assistant доступен только при открытом UI через аутентифицированную HA/Ingress browser-session.

## Порты и параметры плеера

При самостоятельной установке `WEB_HOST` и `WEB_PORT` задают адрес веб-интерфейса. По умолчанию это `0.0.0.0:8080`. Если к мосту обращается только локальный прокси на том же хосте, можно выбрать `127.0.0.1`. Для Ingress порт назначает Supervisor. Базовые порты плееров в аддонах — 8928 (stable), 9028 (RC) и 9128 (beta). Для параллельных экземпляров выделите разные диапазоны. При необходимости задайте `listen_port` для отдельного плеера.

Пример структуры файла. Поручите создание идентификаторов интерфейсу. При ручном редактировании сохраните остальные параметры.

```json
{
  "CONFIG_SCHEMA_VERSION": 6,
  "players": [
    {
      "id": "living-room",
      "name": "Living Room",
      "backend": {"type": "bluetooth_a2dp", "mac": "AA:BB:CC:DD:EE:FF"},
      "listen_port": 8935,
      "start_in_standby": false
    },
    {
      "id": "desk",
      "name": "Desk",
      "backend": {"type": "pulse_sink", "sink": "alsa_output.usb-example.analog-stereo"}
    }
  ]
}
```

Возьмите фактическое имя выхода на странице «Оборудование». В `PLAYER_STATE` изменяемые значения привязаны к идентификатору конфигурации. См. [схему настроек](https://github.com/trudenboy/sendspin-bt-bridge/blob/main/src/sendspin_bridge/config/schema.json).

## Справочник по `config.json`

### Основные ключи

| Ключ | Тип | Описание |
|---|---|---|
| `SENDSPIN_SERVER` | string | Хост Music Assistant или `auto` |
| `SENDSPIN_OWN_SERVER_ONLY` | bool | Принимать только свой Music Assistant (из `SENDSPIN_SERVER` или адреса Music Assistant, либо работающий на той же машине), когда другой Music Assistant в сети пытается забрать колонку. По умолчанию `true` |
| `SENDSPIN_PORT` | integer | Порт Sendspin WebSocket |
| `WEB_HOST` | string | Адрес для прямого доступа к мосту |
| `SENDSPIN_PAIRING` | boolean | Требовать сопряжение перед воспроизведением |
| `SENDSPIN_SOURCE` | boolean | Включить экспериментальный источник Sendspin |
| `PLAYOUT_SYNC` | string | `off`, `measure` или `loop` |
| `PLAYOUT_RATE` | boolean | Разрешить плавную коррекцию скорости воспроизведения |
| `players` | array | Сохранённые параметры плееров |
| `PLAYER_STATE` | object | Значения плееров, которые обновляет мост |
| `WEB_PORT` | integer или `null` | Override прямого web-порта |
| `BASE_LISTEN_PORT` | integer или `null` | Необязательный base port для автоматически назначаемых listener'ов устройств |
| `BRIDGE_NAME` | string | Необязательная метка экземпляра |
| `TZ` | string | Часовой пояс IANA |
| `PULSE_LATENCY_MSEC` | integer | Подсказка аудиобуфера |
| `BT_CHECK_INTERVAL` | integer | Интервал проверки Bluetooth |
| `BT_MAX_RECONNECT_FAILS` | integer | Лимит неудачных подключений, 0 без ограничений |
| `BT_CHURN_THRESHOLD` | integer | Порог изоляции частых переподключений; `0` отключает |
| `BT_CHURN_WINDOW` | number | Окно времени в секундах для обнаружения churn (по умолчанию `300`) |
| `PREFER_SBC_CODEC` | boolean | Предпочтение кодека с меньшей нагрузкой |
| `DISABLE_PA_RESCUE_STREAMS` | boolean | Выгрузить PulseAudio `module-rescue-streams` при старте, чтобы предотвратить смещение sink при переподключении |
| `COMPENSATE_OUTPUT_LATENCY` | boolean | Вычитать задержку аудиобуфера (`PULSE_LATENCY_MSEC`) из расписания воспроизведения, чтобы звук выходил из аудиосервера вовремя. По умолчанию `true`; `false` возвращает поведение до 3.1.0-beta.7 (колонки отстают на эту задержку). Переопределяется `SENDSPIN_COMPENSATE_OUTPUT_LATENCY` |
| `PLAYOUT_DIAG` | boolean | Добавить в строку журнала `Clock diag:` скорость собственных часов аудиовыхода. Воспроизведение не меняется. По умолчанию `false`. Переопределяется `SENDSPIN_PLAYOUT_DIAG` |
| `EXPERIMENTAL_AIR_SENSOR` | boolean | Экспериментальный датчик эфира: измеряет, когда звук каждой SBC-колонки уходит в эфир и насколько это отличается от расписания. Нужны синхронизация воспроизведения в `measure` или `loop` и `CAP_NET_RAW`; в `measure` воспроизведение не меняется, в `loop` колонка ещё и корректируется раз на старт потока. Начинает действовать после перезапуска моста. По умолчанию `false`. См. [Датчик эфира](/sendspin-bt-bridge/ru/bluetooth-speakers/#датчик-эфира-экспериментально) |
| `DUPLICATE_DEVICE_CHECK` | boolean | Обнаружение дублирующихся устройств между bridge-экземплярами |
| `AUTH_ENABLED` | boolean | Включить локальную auth-защиту вне HA addon mode; в HA addon mode auth всегда принудительно включена |
| `SESSION_TIMEOUT_HOURS` | integer | Срок жизни browser-сессии |
| `BRUTE_FORCE_PROTECTION` | boolean | Включить временную блокировку после неудачных входов |
| `BRUTE_FORCE_MAX_ATTEMPTS` | integer | Максимум попыток в окне |
| `BRUTE_FORCE_WINDOW_MINUTES` | integer | Rolling window для неудачных входов |
| `BRUTE_FORCE_LOCKOUT_MINUTES` | integer | Длительность блокировки |
| `MA_API_URL` | string | URL REST API Music Assistant |
| `MA_API_TOKEN` | string | Токен Music Assistant API |
| `MA_USERNAME` | string | Username, использованный при последнем успешном MA login-flow |
| `MA_AUTO_SILENT_AUTH` | boolean | Разрешить addon/Ingress-страницам пробовать silent-создание HA-backed MA-токена при открытии |
| `MA_ADDON_SLUG` | string | Slug аддона Music Assistant из стороннего репозитория, через который мосту можно входить (для официального и локального аддона не нужен) |
| `AI_ENABLED` | boolean | Экспериментальный AI-ассистент, включён при новой установке |
| `MCP_ENABLED` | boolean | Экспериментальный сервер MCP, включён при новой установке |
| `UPDATE_CHANNEL` | string | Канал обновлений: `stable`, `rc` или `beta` |
| `AUTO_UPDATE` | boolean | Разрешить auto-update там, где он поддерживается |
| `CHECK_UPDATES` | boolean | Включить проверку обновлений |
| `LOG_LEVEL` | string | Базовый уровень логирования: `DEBUG`, `INFO`, `WARNING`, `ERROR` |
| `HA_AREA_NAME_ASSIST_ENABLED` | boolean | Автоматическое определение имён зон Home Assistant для адаптеров |
| `STARTUP_BANNER_GRACE_SECONDS` | integer | Секунды до появления баннера запуска (0–300) |
| `RECOVERY_BANNER_GRACE_SECONDS` | integer | Секунды до появления баннеров восстановления/ошибок (0–300) |
| `TRUSTED_PROXIES` | array | Дополнительные proxy IP, которым разрешено передавать trusted Ingress headers |

### Автоматически управляемые ключи

Следующие ключи записываются bridge во время работы и обычно не требуют ручного редактирования:

| Ключ | Тип | Описание |
|---|---|---|
| `CONFIG_SCHEMA_VERSION` | integer | Внутренняя версия схемы для миграций конфига |
| `AUTH_PASSWORD_HASH` | string | PBKDF2-SHA256 хеш пароля веб-интерфейса |
| `SECRET_KEY` | string | Ключ подписи сеанса |
| `MA_AUTH_PROVIDER` | string | Провайдер авторизации текущего подключения к MA (`"ha"` и т.д.) |
| `MA_TOKEN_INSTANCE_HOSTNAME` | string | Hostname экземпляра MA, выдавшего токен |
| `MA_TOKEN_LABEL` | string | Понятная метка сохранённого MA-токена |
| `MA_ACCESS_TOKEN` | string | Текущий OAuth access token MA |
| `MA_REFRESH_TOKEN` | string | OAuth refresh token MA для автоматического обновления |
| `HA_ADAPTER_AREA_MAP` | object | Привязка MAC адаптера → зона Home Assistant |

> **Чувствительные поля:** `AUTH_PASSWORD_HASH`, `SECRET_KEY`, `MA_ACCESS_TOKEN` и `MA_REFRESH_TOKEN` удаляются из скачиваемого конфига. **Upload** сохраняет серверные значения этих ключей.

## Переменные окружения

Bridge читает переменные окружения при запуске. Они делятся на три группы: **bootstrap-переменные**, которые вы задаёте сами, **контейнерные внутренности**, устанавливаемые `entrypoint.sh`, и **переменные аддона Home Assistant**, внедряемые Supervisor.

### Bootstrap-переменные

Наиболее часто используемые overrides. `CONFIG_DIR` всегда определяет, где находится `config.json`, а env-override для `WEB_PORT` / `BASE_LISTEN_PORT` разрешаются раньше сохранённых значений конфига.

| Переменная | По умолчанию | Описание |
|---|---|---|
| `CONFIG_DIR` | `/config` | Путь к директории конфига |
| `WEB_PORT` | `8080` (standalone) | Override прямого web UI порта для Docker / LXC / systemd. **Игнорируется в HA addon mode** — Supervisor назначает ingress-порт динамически, параллельного прямого listener'а bridge не открывает. |
| `BASE_LISTEN_PORT` | `8928` (standalone) | Стартовый порт для auto-assigned player listeners. В HA addon mode per-channel дефолты: stable `8928`, rc `9028`, beta `9128` (чтобы варианты аддона не конфликтовали). |
| `TZ` | из конфига | Override часового пояса, используемый при инициализации локального времени runtime |
| `BRIDGE_NAME` | из конфига | Необязательный override имени bridge до появления сохранённого имени |
| `LOG_LEVEL` | `INFO` | Уровень логирования: `DEBUG`, `INFO`, `WARNING`, `ERROR`. Также задаётся через конфиг или веб-интерфейс |
| `DEMO_MODE` | *(не задана)* | Установите `1`, `true` или `yes` для запуска в демо/эмуляционном режиме без реального Bluetooth-оборудования |
| `SENDSPIN_NAME` | `Sendspin-{hostname}` | Override префикса имени плеера по умолчанию |
| `SENDSPIN_STATIC_DELAY_MS` | `0` | Глобальный override статической задержки звука в миллисекундах (0–5 000). Значения вне диапазона клампятся; отрицательные значения в sendspin 7.0+ больше не принимаются. |

### Контейнерные внутренности

Устанавливаются автоматически `entrypoint.sh` при запуске контейнера. Ручная настройка требуется редко.

| Переменная | По умолчанию | Описание |
|---|---|---|
| `PULSE_SERVER` | *(автоопределение)* | Путь к сокету PulseAudio / PipeWire (например, `unix:/run/audio/pulse.sock`) |
| `PULSE_LATENCY_MSEC` | из конфига (`600`) | Подсказка задержки PulseAudio в миллисекундах; берётся из ключа конфига `PULSE_LATENCY_MSEC` |
| `SENDSPIN_COMPENSATE_OUTPUT_LATENCY` | из конфига (`1`) | `0` выключает компенсацию задержки выхода независимо от `COMPENSATE_OUTPUT_LATENCY` |
| `SENDSPIN_PLAYOUT_DIAG` | из конфига (`0`) | `1` включает диагностику часов воспроизведения независимо от `PLAYOUT_DIAG` |
| `AUDIO_UID` | `1000` | User ID для доступа к сокету PulseAudio |
| `AUDIO_GID` | *(из сокета)* | Group ID для доступа к сокету PulseAudio |
| `DBUS_SYSTEM_BUS_ADDRESS` | *(автоопределение)* | Путь к системному сокету D-Bus |
| `STARTUP_DEPENDENCY_WAIT_ATTEMPTS` | `45` | Максимальное число попыток ожидания D-Bus, Bluetooth и аудио при старте |
| `STARTUP_DEPENDENCY_WAIT_DELAY_SECONDS` | `1` | Задержка в секундах между проверками зависимостей при старте |

Маршрутизация синка конкретного устройства не является контрактом переменной окружения: daemon передаёт найденный sink напрямую в свойство GStreamer `pulsesink device`.

### Переменные аддона Home Assistant

Внедряются HA Supervisor; с точки зрения bridge — только для чтения.

| Переменная | По умолчанию | Описание |
|---|---|---|
| `SUPERVISOR_TOKEN` | *(только HA)* | Токен API Home Assistant Supervisor; его наличие активирует addon-режим |
| `HA_CORE_URL` | `http://homeassistant:8123` | URL Home Assistant Core для auth-flow и API-вызовов |
| `HOSTNAME` | *(системный)* | Hostname контейнера; используется для определения типа аддона |
| `SENDSPIN_HA_OPTIONS_FILE` | `/data/options.json` | Путь к файлу опций аддона, записанному Supervisor |
| `SENDSPIN_HA_CONFIG_FILE` | `/data/config.json` | Путь к транслированному конфигу, используемому в addon-режиме |
