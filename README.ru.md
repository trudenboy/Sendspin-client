# [Sendspin](https://www.sendspin-audio.com/) Bluetooth Bridge

[![GitHub Release](https://img.shields.io/github/v/release/trudenboy/sendspin-bt-bridge?style=flat&logo=github)](https://github.com/trudenboy/sendspin-bt-bridge/releases/latest)
[![CI](https://img.shields.io/github/actions/workflow/status/trudenboy/sendspin-bt-bridge/ci.yml?branch=main&label=CI&logo=githubactions)](https://github.com/trudenboy/sendspin-bt-bridge/actions/workflows/ci.yml)
[![Docker Pulls](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fghcr-badge.elias.eu.org%2Fapi%2Ftrudenboy%2Fsendspin-bt-bridge%2Fsendspin-bt-bridge&query=downloadCount&label=Docker%20Pulls&logo=docker&color=blue)](https://github.com/trudenboy/sendspin-bt-bridge/pkgs/container/sendspin-bt-bridge)
[![HA Installs](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fanalytics.home-assistant.io%2Faddons.json&query=%24%5B%2285b1ecde_sendspin_bt_bridge%22%5D.total&label=HA%20Installs&logo=homeassistant&color=18bcf2)](https://analytics.home-assistant.io/apps/)
[![GitHub Stars](https://img.shields.io/github/stars/trudenboy/sendspin-bt-bridge?style=flat&logo=github)](https://github.com/trudenboy/sendspin-bt-bridge/stargazers)
[![License: MIT](https://img.shields.io/github/license/trudenboy/sendspin-bt-bridge?style=flat&color=9070B8)](LICENSE)
[![Try Demo](https://img.shields.io/badge/Try_Demo-Live-brightgreen?style=flat&logo=render)](https://sendspin-demo.onrender.com)
[![Donate via WhyDonate](https://img.shields.io/badge/WhyDonate-Support-00a884?style=flat&logoColor=white)](https://whydonate.com/donate/sendspin-bluetooth-bridge)
[![Donate Crypto via NOWPayments](https://img.shields.io/badge/Crypto-NOWPayments-1976D2?style=flat&logo=bitcoin&logoColor=white)](https://nowpayments.io/donation/trudenboy)

**🏠 [Лендинг](https://sendspin-bt-bridge.pages.dev/ru/)** · **📖 [Документация](https://trudenboy.github.io/sendspin-bt-bridge/ru/)** · **🚀 [Демо](https://sendspin-demo.onrender.com)** · **💜 [Поддержать](#поддержать-проект)** · **🇬🇧 [English version](README.md)**

[История изменений](CHANGELOG.md) · [Дорожная карта](ROADMAP.ru.md) · [Участие в разработке](CONTRIBUTING.md) · [Безопасность](SECURITY.md)

Слушайте [Music Assistant](https://www.music-assistant.io/) на Bluetooth-колонках, в наушниках, через USB-ЦАП или HDMI. Экспериментальный режим источника работает в обратную сторону. Передавайте звук с телефона или локального входа в Music Assistant и выбирайте комнату или группу для воспроизведения.

![Устройства в веб-интерфейсе моста](docs-site/public/screenshots/v3/ru-devices.png)

## Что потребуется

- Music Assistant 2.11 с включённым провайдером [Sendspin](https://www.music-assistant.io/player-support/sendspin/).
- Linux с PulseAudio или PipeWire. Для Bluetooth нужны адаптер и колонка или гарнитура с A2DP. Для проводного подключения выберите локальный выход.
- Python 3.13+ при нативной установке. Стабильный образ поддерживает AMD64, ARM64 и ARMv7.

### Проверено на

| Платформа | Оборудование | Аудиосистема |
|-----------|-------------|-------------|
| Home Assistant OS 17+ | Proxmox VM, Raspberry Pi 4/5 | PulseAudio 17 |
| Ubuntu 22.04 / 24.04 | x86_64, aarch64 | PulseAudio / PipeWire |
| Proxmox VE 8.x LXC | x86_64 | PulseAudio |
| OpenWrt 23+ LXC | aarch64, armv7 | PulseAudio |

## Знакомство с интерфейсом

Откройте [онлайн-демо](https://sendspin-demo.onrender.com) или запустите [локальную демоверсию](ui/README.md) с виртуальными плеерами, группами и диагностикой. Для воспроизведения звука выберите способ установки ниже.

## Быстрый старт: Home Assistant

Самый быстрый путь — установить Home Assistant addon.

[![Добавить репозиторий в HA](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Ftrudenboy%2Fsendspin-bt-bridge)

1. Добавьте репозиторий в Home Assistant.
2. Установите **Sendspin Bluetooth Bridge** через Add-on Store.
3. Запустите аддон и откройте веб-интерфейс из боковой панели HA.
4. Откройте **Настройки → Music Assistant**, войдите в аккаунт и выберите **Устройства → Добавить устройство**. Запустите музыку на новом плеере.

Полный гайд по Home Assistant: <https://trudenboy.github.io/sendspin-bt-bridge/ru/installation/ha-addon/>

## Быстрый старт: Docker

```bash
git clone https://github.com/trudenboy/sendspin-bt-bridge.git
cd sendspin-bt-bridge
docker compose up -d
```

Откройте `http://<host-ip>:8080/` и следуйте инструкциям на экране. Полный гайд по Docker: <https://trudenboy.github.io/sendspin-bt-bridge/ru/installation/docker/>

## Выберите вариант развёртывания

| Вариант | Для кого | Путь установки | Документация |
|---|---|---|---|
| **Home Assistant Addon** | Пользователи HAOS / Supervised | Add-on Store | [Открыть гайд](https://trudenboy.github.io/sendspin-bt-bridge/ru/installation/ha-addon/) |
| **Docker** | Обычные Linux-хосты | `docker compose up -d` | [Открыть гайд](https://trudenboy.github.io/sendspin-bt-bridge/ru/installation/docker/) |
| **Raspberry Pi** | Установки на Pi | Настройка на базе Docker | [Открыть гайд](https://trudenboy.github.io/sendspin-bt-bridge/ru/installation/raspberry-pi/) |
| **Proxmox / OpenWrt LXC** | Маршрутизаторы, appliance-сценарии и лёгкие хосты | Bootstrap-скрипт на хосте | [Открыть гайд](https://trudenboy.github.io/sendspin-bt-bridge/ru/installation/lxc/) |

## Воспроизведение и управление

- [Устройства](https://trudenboy.github.io/sendspin-bt-bridge/ru/devices/) показывают выходы и источники. Выберите для каждого плеера режим ожидания, удержание выхода или отключение в простое. Чтобы подключить телефон к колонке, освободите её.
- [Оборудование](https://trudenboy.github.io/sendspin-bt-bridge/ru/hardware/) показывает сопряжения Bluetooth, питание адаптеров, профили звуковых карт, порты и входы.
- [Группы](https://trudenboy.github.io/sendspin-bt-bridge/ru/group-sync-tuning/) позволяют открыть калибровку Music Assistant и подстроить задержку на слух. Компенсация сохраняется с учётом адаптера, кодека и частоты дискретизации.
- [Диагностика](https://trudenboy.github.io/sendspin-bt-bridge/ru/troubleshooting/) различает Bluetooth-соединение, аудиоканал и вход в аккаунт. Мастер проверок работает без AI. В новых установках AI и MCP включены. Обновление сохраняет ваши настройки.

![Подстройка группы во время воспроизведения](docs-site/public/screenshots/v3/ru-tune.png)

## Обновление с 2.x

Создайте резервную копию каталога конфигурации. Схема 6 переносит колонки в `players` и хранит состояние в `PLAYER_STATE`. Настраивайте плееры в интерфейсе моста. В форме аддона Home Assistant остались только параметры запуска. [Порядок обновления](https://trudenboy.github.io/sendspin-bt-bridge/ru/configuration/).

## Архитектура и автоматизация

Интерфейс Vue работает с FastAPI через `/api/v1`. Снимок состояния доступен по `/api/v1/status`, поток событий SSE — по `/api/v1/events`. Для обновления автоматизаций используйте [справочник API](https://trudenboy.github.io/sendspin-bt-bridge/ru/api/). Каждый плеер запускается в отдельном процессе Sendspin. Клиент источника передаёт захваченный звук в Music Assistant для маршрутизации. [Схемы процессов и звукового тракта](https://trudenboy.github.io/sendspin-bt-bridge/ru/architecture/).

Стабильная версия и патчи разрабатываются в `main` и `bugfix`. Ветки `rc` и `beta` ведут две следующие версии. [Дорожная карта](ROADMAP.ru.md).

## Карта документации

Полные инструкции и справка живут на docs site:

- [Установка](https://trudenboy.github.io/sendspin-bt-bridge/ru/installation/ha-addon/)
- [Конфигурация](https://trudenboy.github.io/sendspin-bt-bridge/ru/configuration/)
- [Веб-интерфейс](https://trudenboy.github.io/sendspin-bt-bridge/ru/web-ui/)
- [Устройства](https://trudenboy.github.io/sendspin-bt-bridge/ru/devices/)
- [API Reference](https://trudenboy.github.io/sendspin-bt-bridge/ru/api/)
- [Устранение неисправностей](https://trudenboy.github.io/sendspin-bt-bridge/ru/troubleshooting/)
- [Архитектура](https://trudenboy.github.io/sendspin-bt-bridge/ru/architecture/)
- [Тестовый стенд](https://trudenboy.github.io/sendspin-bt-bridge/ru/test-stand/)

## Сообщество и поддержка

- [GitHub Issues](https://github.com/trudenboy/sendspin-bt-bridge/issues)
- [Обсуждение в сообществе Music Assistant](https://github.com/orgs/music-assistant/discussions/5061)
- [Тема в сообществе Home Assistant](https://community.home-assistant.io/t/sendspin-bluetooth-bridge-turn-any-bt-speaker-into-an-ma-player-and-ha/993762)
- [Канал в Discord](https://discord.com/channels/330944238910963714/1479933490991599836)

## Поддержать проект

[![Donate via WhyDonate](https://img.shields.io/badge/Donate-WhyDonate-00a884?style=for-the-badge&logoColor=white)](https://whydonate.com/donate/sendspin-bluetooth-bridge)
[![Donate Crypto via NOWPayments](https://img.shields.io/badge/Donate-Crypto-1976D2?style=for-the-badge&logo=bitcoin&logoColor=white)](https://nowpayments.io/donation/trudenboy)
[![Tip on Lightning](https://img.shields.io/badge/⚡-Tip_Sats-F7931A?style=for-the-badge&logoColor=white)](https://getalby.com/p/treepersistent936456)

Если этот мост сэкономил вам время или хорошо лёг в вашу систему — можно поддержать разработку:

- 💚 [WhyDonate](https://whydonate.com/donate/sendspin-bluetooth-bridge) — разовые и регулярные донаты, карты / iDEAL / SEPA, донор выбирает сумму
- 💜 [Boosty](https://boosty.to/trudenboy) — для аудитории СНГ, разовые и регулярные донаты
- 💎 [Крипта через NOWPayments](https://nowpayments.io/donation/trudenboy) — one-click страница доната, 70+ монет, без регистрации

### Прямые крипто-адреса (0% комиссии, без посредников)

- ⚡ Lightning: `treepersistent936456@getalby.com`
- ₿ BTC: `bc1qkxj9fgc78288udyn7mu4d3m5t0mvw8qsj8zga8`
- 💵 USDT (TRC20): `TYX4TVFNkfJWhSVNLQiJK8o3Yafw8WxAgJ`
- 💵 USDT / ETH (ERC20 / BSC / Polygon): `0x1ed18de295f3448538d36204dbc156da038046e8`

Проект под лицензией MIT и останется бесплатным независимо от донатов — нет premium-тиров и платных функций. Хороший баг-репорт или pull request не менее ценны.

См. [полную страницу поддержки](https://trudenboy.github.io/sendspin-bt-bridge/ru/support/) с FAQ и дополнительными платёжными сетями.

## Ссылки по проекту

- [Участие в разработке](CONTRIBUTING.md)
- [Дорожная карта (RU)](ROADMAP.ru.md)
- [Roadmap (EN)](ROADMAP.md)
- [Лицензия (MIT)](LICENSE)
- [История изменений](CHANGELOG.md)
- [Политика безопасности](SECURITY.md)
- [Кодекс поведения](CODE_OF_CONDUCT.md)
- [История проекта](docs/history/v1-v2.0.ru.md)
