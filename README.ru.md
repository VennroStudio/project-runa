![Project Runa — сереброволосая Руна у стеклянной клавиатуры с панелями кода, поиска и изображения](outputs/runa/docs/media/runa-cover.webp)

**Project Runa** — компаньон Codex для рабочего стола Linux. Руна следит за ходом работы, поднимает взгляд, когда Codex говорит, и переходит между мониторами вместе со своими экранами.

[English](README.md) · [Быстрый старт](#быстрый-старт) · [Устройство проекта](#устройство-проекта) · [Обзор компаньонов](outputs/runa/docs/companion-research.md)

## Руна за работой

![Руна печатает, отвлекается на реплику и возвращается к клавиатуре. Все три рабочие панели остаются открытыми](outputs/runa/docs/media/runa-workbench.gif)

Снято в приложении на Linux с моделью Руны и локальной демонстрационной сессией. [Кадр рабочего стола в полном размере](outputs/runa/docs/media/runa-workbench.webp) · [Панели крупным планом](outputs/runa/docs/media/runa-panels.webp)

| Что происходит | Что делает Руна |
| --- | --- |
| Codex читает, редактирует или тестирует код | Консоль добавляет текущую операцию и оставляет на экране недавние записи. |
| Codex ищет в интернете | На стеклянной панели видны запрос, выдача и открываемая страница. |
| Codex генерирует или открывает изображение | Панель показывает ход генерации, а затем доступную локальную картинку. |
| Codex говорит | Губы двигаются в такт звуку, а Руна поднимает взгляд от клавиатуры и возвращается к работе в паузе. |
| Ты переходишь на другой экран или включаешь музыку | Руна может пойти за указателем, сесть на край окна или покачиваться под музыку. |

## Быстрый старт

Сейчас приложение работает на **Linux x86_64 с X11**. Поддержка Windows и macOS в планах. На Ubuntu 24.04 или совместимой системе установи зависимости и запусти Руну из терминала.

```bash
sudo apt install git gjs python3-gi python3-pil python3-xlib \
  gir1.2-gtk-3.0 gir1.2-webkit2-4.1 gir1.2-wnck-3.0 \
  gir1.2-pango-1.0 libayatana-appindicator3-1 libpulse0 librsvg2-common

git clone https://github.com/VennroStudio/project-runa.git
cd project-runa
/usr/bin/python3 outputs/runa/companion.py
```

При первом запуске выбери свою **гуманоидную модель VRM 1.0** в **Runa Settings… → Choose VRM 1.0 Model…**. Приложение сохранит локальную копию, поэтому исходник можно переместить. В демо используется модель Руны из проекта. Для запуска укажи свою модель в настройках или положи её в `outputs/runa/assets/runa.vrm` как локальную модель по умолчанию.

Руна читает новые рабочие события из локальных сессий Codex. Для движения губ она использует звук Codex Desktop через сервер, совместимый с PulseAudio. Подробности про трей, перемещение и режимы воспроизведения есть в [руководстве приложения](outputs/runa/README.md).

<details>
<summary><strong>Дополнительный плагин Codex и голосовые напоминания</strong></summary>

Плагин передаёт Codex правила общения и подключает локальные MCP-инструменты для голосовых напоминаний. Чтобы он мог запускать Руну при подключении, установи приложение в каталог, который указан в пользовательской службе:

```bash
mkdir -p "$HOME/App/Runa-Codex" "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
cp -a outputs/runa/. "$HOME/App/Runa-Codex/"
install -m 644 outputs/runa/runa-desktop.service \
  "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/runa-desktop.service"
systemctl --user daemon-reload
systemctl --user start runa-desktop.service

/usr/bin/python3 -m pip install --target "$HOME/.local/share/runa-codex/mcp-runtime" 'mcp>=1.12,<2'
codex plugin marketplace add "$PWD/outputs/runa-plugins"
codex plugin add runa@runa-local
```

Для команды Python нужен `pip` из пакета `python3-pip`. После установки открой новую сессию Codex и проверь хук в `/hooks`, если Codex попросит. Голосовые напоминания возвращаются в активный звонок через плагин. [Код плагина](outputs/runa-plugins/plugins/runa) · [Документация хуков Codex](https://learn.chatgpt.com/docs/hooks)

</details>

## Устройство проекта

| Путь | Назначение |
| --- | --- |
| `outputs/runa/companion.py` | Окно GTK, трей и связь с WebKit |
| `outputs/runa/work_rollouts.py`, `work_events.py`, `work_scenes.py` | Чтение событий Codex, распознавание действий и выбор сцены |
| `outputs/runa/stage.js`, `avatar3d.js` | Сцена Three.js, движения и отрисовка VRM |
| `outputs/runa-plugins/plugins/runa` | Плагин Codex и MCP-инструменты для напоминаний |
| `outputs/runa/tests` | Точечные тесты и проверки реального рендерера |

Команда `/usr/bin/python3 outputs/runa/tests/check.py --quick` запускает тесты Python и GJS. Полный прогон использует headless Chrome и локальную модель в `outputs/runa/assets/runa.vrm`. Флаг `--webkit` добавляет проверку GTK, WebKit и MCP через Xvfb и отдельную сессию D-Bus.

[Правила проекта](AGENTS.md) · [Обзор компаньонов и приоритеты реализации](outputs/runa/docs/companion-research.md)
