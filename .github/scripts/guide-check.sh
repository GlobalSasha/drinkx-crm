#!/usr/bin/env bash
# Напоминание: PR меняет экраны, а руководство /guide — нет.
#
# Вход: список изменённых файлов на stdin, текст описания PR в $PR_BODY.
# Выход 0 — всё в порядке, 1 — экраны менялись без гайда и без отметки
# «Гайд не меняется» в описании PR. Правило: CLAUDE.md → «Руководство /guide».
set -euo pipefail

changed=$(cat)

# Что видит пользователь: страницы и компоненты веб-приложения, без тестов.
ui=$(printf '%s\n' "$changed" \
  | grep -E '^apps/web/(app|components)/.+\.(tsx|ts)$' \
  | grep -vE '\.test\.tsx?$' \
  | grep -vE '^apps/web/app/\(app\)/guide/' || true)

if [ -z "$ui" ]; then
  echo "Экраны не менялись — гайд не нужен."
  exit 0
fi

if printf '%s\n' "$changed" | grep -qE '^apps/web/(app/\(app\)/guide/page\.tsx|lib/releases\.ts)$'; then
  echo "Гайд или «Что нового» обновлены вместе с экранами."
  exit 0
fi

if printf '%s' "${PR_BODY:-}" | grep -qiE -- '- \[[xх]\] *Гайд не меняется'; then
  echo "В описании PR отмечено «Гайд не меняется»."
  exit 0
fi

echo "::warning title=Гайд /guide не обновлён::PR меняет экраны, но не трогает apps/web/app/(app)/guide/page.tsx и apps/web/lib/releases.ts."
{
  echo "### Гайд /guide не обновлён"
  echo
  echo "PR меняет экраны:"
  printf '%s\n' "$ui" | sed 's/^/- `/; s/$/`/'
  echo
  echo "Если пользователь увидит изменение — обновите «Что нового» (\`apps/web/lib/releases.ts\`)"
  echo "и раздел гайда (\`apps/web/app/(app)/guide/page.tsx\`)."
  echo "Если изменение чисто техническое — отметьте в описании PR «Гайд не меняется»;"
  echo "проверка перезапустится сама."
} >> "${GITHUB_STEP_SUMMARY:-/dev/stdout}"
exit 1
