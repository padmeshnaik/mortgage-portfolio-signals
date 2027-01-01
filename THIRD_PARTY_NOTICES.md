# Third-party notices

This inventory describes components used by Mortgage Portfolio Signals. It grants no license to the original application. The repository contains source, dependency locks, a derived map, its license and synthetic application screenshots. The lockfiles reference dependencies that installers obtain separately.

## Assets visible in the application

| Resource | Attribution and handling |
| --- | --- |
| US state paths | Derived from US Atlas 3.0.1, copyright 2013–2019 Michael Bostock, using U.S. Census Bureau cartographic boundaries. Retain the [ISC copyright and permission notice](frontend/public/us-atlas-LICENSE.txt). The [geography guide](docs/geography.md) records the projection, rounding, input checksums and reproduction procedure. |
| Inter variable font | Copyright 2020 The Inter Project Authors. The browser imports `@fontsource-variable/inter` under SIL OFL 1.1. Retain the font copyright and OFL text with redistributed font files. See [Inter](https://github.com/rsms/inter) and the notice below. |
| Lucide icons | `lucide-react` ships the Lucide ISC notice and an MIT notice for icons derived from Feather. Keep both. See the installed notice below. |
| Charts | Apache ECharts, copyright 2017–2026 The Apache Software Foundation. This product includes software developed at [The Apache Software Foundation](https://www.apache.org/). Include the [Apache 2.0 license](https://www.apache.org/licenses/LICENSE-2.0) and applicable NOTICE material with distributed builds. Its rendering dependency zrender carries a separate BSD-3-Clause notice, copyright 2017 Baidu Inc. |
| PDF text | [ReportLab integration](backend/src/risklens/report_pdf.py) uses packaged Bitstream Vera regular and bold and references the STSong-Light CID font for certain characters. Review the Vera font terms bundled with ReportLab for embedded subsets. CID display can depend on viewer support. No standalone PDF fonts or research reports are committed. |
| Screenshots | Captured from Mortgage Portfolio Signals using Playwright, the local public synthetic application and seed 42. The images show the resources above. The recording is excluded from Git. |

## Distribution review

- **Frontend.** Retain applicable copyright, permission, disclaimer and attribution text from the exact packages included in the bundle. Check MIT and BSD dependencies, Apache notices, Inter, the icons and the US Atlas license in the final distribution. A Vite build alone does not verify notice completeness.
- **Python and native wheels.** Review bundled libraries separately, especially NumPy, PyArrow, Pillow, cryptography and psycopg-binary. Both psycopg packages declare LGPL-3.0-only. Check source, license and replacement requirements before distributing binaries or images. Preserve file-level notices for MPL dependencies. Python-dateutil offers alternative licenses. Check the installed terms when selecting one.
- **Services and build tools.** The Python Redis client is MIT. The pinned Redis 7.4 server has separate [RSALv2 or SSPLv1 terms](https://redis.io/legal/licenses/). Review the intended hosting and redistribution model before shipping it. The standalone public stack has no Redis server. PostgreSQL uses the [PostgreSQL License](https://www.postgresql.org/about/licence/). Review the exact Python, Debian, Alpine, uv and service image contents before distributing containers. The test workflow references GitHub checkout and setup-node actions. Node, browser binaries, Docker Desktop and the temporary documentation tools are external tooling.
- **Research sources.** No permission to distribute vendor records, notebooks, manuals or private reports is implied. See [research attribution](docs/pilot-spec.md#research-attribution) for the official sources and synthetic assumptions. The offline adapter uses the Mortgage Portfolio Signals interchange format.

## Dependency inventory

The following groups cover the resolved package names in [uv.lock](backend/uv.lock) and [package-lock.json](frontend/package-lock.json), including development, transitive and platform-dependent packages. Versions and hashes remain in the locks. Groups use package declarations. A dependency's own license files take precedence. Check the final binary separately before redistribution.

### Python

- **Apache-2.0** — `opentelemetry-api`, `pyarrow`, `tzdata`
- **Apache-2.0 OR BSD-2-Clause** — `packaging`
- **Apache-2.0 OR BSD-3-Clause** — `cryptography`
- **BSD** — `amqp`, `billiard`, `vine`
- **BSD (ReportLab)** — `reportlab`
- **BSD (Windows metadata)** — `colorama`
- **BSD 3-Clause License** — `pandas`
- **BSD License** — `prompt-toolkit`
- **BSD-2-Clause** — `pygments`
- **BSD-3-Clause** — `authlib`, `celery`, `click`, `httpcore`, `httpcore2`, `httpx`, `idna`, `joserfc`, `kombu`, `markupsafe`, `pycparser`, `pypdf`, `python-dotenv`, `starlette`, `uvicorn`
- **BSD-3-Clause (conditional)** — `httpx2-jsfetch`
- **BSD-3-Clause AND 0BSD AND MIT AND CC0-1.0** — `numpy`
- **BSD-3-Clause AND MIT** — `httpx2`
- **Dual License** — `python-dateutil`
- **LGPL-3.0-only** — `psycopg`, `psycopg-binary`
- **MIT** — `alembic`, `annotated-doc`, `annotated-types`, `anyio`, `charset-normalizer`, `click-didyoumean`, `click-repl`, `fastapi`, `h11`, `iniconfig`, `mako`, `pluggy`, `pydantic`, `pydantic-core`, `pydantic-settings`, `pytest`, `pytz`, `redis`, `ruff`, `six`, `sqlalchemy`, `truststore`, `typing-inspection`, `tzlocal`
- **MIT License** — `duckdb`, `wcwidth`
- **MIT-0** — `cffi`
- **MIT-CMU** — `pillow`
- **MPL-2.0** — `certifi`
- **New BSD** — `click-plugins`
- **PSF-2.0** — `typing-extensions`

### JavaScript and CSS

- **0BSD** — `tslib`
- **Apache-2.0** — `@eslint/config-array`, `@eslint/config-helpers`, `@eslint/core`, `@eslint/object-schema`, `@eslint/plugin-kit`, `@humanfs/core`, `@humanfs/node`, `@humanfs/types`, `@humanwhocodes/module-importer`, `@humanwhocodes/retry`, `aria-query`, `baseline-browser-mapping`, `detect-libc`, `echarts`, `eslint-visitor-keys`, `expect-type`, `playwright`, `playwright-core`, `typescript`, `xml-name-validator`
- **BSD-2-Clause** — `entities`, `eslint-scope`, `espree`, `estraverse`, `esutils`, `uri-js`, `webidl-conversions`
- **BSD-3-Clause** — `esquery`, `source-map-js`, `tough-cookie`, `zrender`
- **BlueOak-1.0.0** — `@isaacs/nonrecursive-glob-match`, `graceful-fs`, `lru-cache`, `minimatch`
- **CC-BY-4.0** — `caniuse-lite`
- **ISC** — `electron-to-chromium`, `flatted`, `glob-parent`, `isexe`, `lru-cache`, `lucide-react`, `picocolors`, `saxes`, `semver`, `which`, `yallist`
- **MIT** — `@babel/code-frame`, `@babel/compat-data`, `@babel/core`, `@babel/generator`, `@babel/helper-compilation-targets`, `@babel/helper-globals`, `@babel/helper-module-imports`, `@babel/helper-module-transforms`, `@babel/helper-string-parser`, `@babel/helper-validator-identifier`, `@babel/helper-validator-option`, `@babel/helpers`, `@babel/parser`, `@babel/runtime`, `@babel/template`, `@babel/traverse`, `@babel/types`, `@cacheable/memory`, `@cacheable/utils`, `@emnapi/core`, `@emnapi/runtime`, `@emnapi/wasi-threads`, `@eslint-community/eslint-utils`, `@eslint-community/regexpp`, `@eslint/js`, `@exodus/bytes`, `@jridgewell/gen-mapping`, `@jridgewell/remapping`, `@jridgewell/resolve-uri`, `@jridgewell/sourcemap-codec`, `@jridgewell/trace-mapping`, `@keyv/bigmap`, `@keyv/serialize`, `@napi-rs/wasm-runtime`, `@oxc-project/types`, `@rolldown/binding-android-arm-eabi`, `@rolldown/binding-android-arm64`, `@rolldown/binding-darwin-arm64`, `@rolldown/binding-darwin-x64`, `@rolldown/binding-freebsd-x64`, `@rolldown/binding-linux-arm-gnueabihf`, `@rolldown/binding-linux-arm64-gnu`, `@rolldown/binding-linux-arm64-musl`, `@rolldown/binding-linux-ppc64-gnu`, `@rolldown/binding-linux-s390x-gnu`, `@rolldown/binding-linux-x64-gnu`, `@rolldown/binding-linux-x64-musl`, `@rolldown/binding-openharmony-arm64`, `@rolldown/binding-wasm32-wasi`, `@rolldown/binding-win32-arm64-msvc`, `@rolldown/binding-win32-x64-msvc`, `@rolldown/pluginutils`, `@tailwindcss/node`, `@tailwindcss/oxide`, `@tailwindcss/oxide-android-arm64`, `@tailwindcss/oxide-darwin-arm64`, `@tailwindcss/oxide-darwin-x64`, `@tailwindcss/oxide-freebsd-x64`, `@tailwindcss/oxide-linux-arm-gnueabihf`, `@tailwindcss/oxide-linux-arm64-gnu`, `@tailwindcss/oxide-linux-arm64-musl`, `@tailwindcss/oxide-linux-x64-gnu`, `@tailwindcss/oxide-linux-x64-musl`, `@tailwindcss/oxide-wasm32-wasi`, `@tailwindcss/oxide-win32-arm64-msvc`, `@tailwindcss/oxide-win32-x64-msvc`, `@tailwindcss/vite`, `@tanstack/query-core`, `@tanstack/react-query`, `@testing-library/dom`, `@testing-library/react`, `@testing-library/user-event`, `@tybys/wasm-util`, `@types/aria-query`, `@types/chai`, `@types/deep-eql`, `@types/estree`, `@types/json-schema`, `@types/node`, `@types/react`, `@types/react-dom`, `@typescript-eslint/eslint-plugin`, `@typescript-eslint/parser`, `@typescript-eslint/project-service`, `@typescript-eslint/scope-manager`, `@typescript-eslint/tsconfig-utils`, `@typescript-eslint/type-utils`, `@typescript-eslint/types`, `@typescript-eslint/typescript-estree`, `@typescript-eslint/utils`, `@typescript-eslint/visitor-keys`, `@vitejs/plugin-react`, `@vitest/mocker`, `@vitest/spy`, `acorn`, `acorn-jsx`, `ajv`, `ansi-regex`, `ansi-styles`, `assertion-error`, `balanced-match`, `bcp-47`, `bcp-47-match`, `brace-expansion`, `browserslist`, `cacheable`, `chai`, `character-entities`, `convert-source-map`, `cookie`, `cross-spawn`, `csstype`, `data-urls`, `debug`, `decimal.js`, `deep-is`, `dequal`, `dom-accessibility-api`, `enhanced-resolve`, `es-module-lexer`, `escalade`, `escape-string-regexp`, `eslint`, `eslint-plugin-react-hooks`, `eslint-plugin-react-refresh`, `estree-walker`, `fast-deep-equal`, `fast-json-stable-stringify`, `fast-levenshtein`, `fdir`, `file-entry-cache`, `find-up`, `flat-cache`, `fsevents`, `gensync`, `globals`, `hashery`, `hermes-estree`, `hermes-parser`, `hookified`, `html-encoding-sniffer`, `ignore`, `imurmurhash`, `is-alphabetical`, `is-alphanumerical`, `is-decimal`, `is-extglob`, `is-glob`, `is-potential-custom-element-name`, `jiti`, `js-tokens`, `jsdom`, `jsesc`, `json-schema-traverse`, `json-stable-stringify-without-jsonify`, `json5`, `keyv`, `levn`, `locate-path`, `lz-string`, `magic-string`, `ms`, `nanoid`, `napi-windows-process-start-time`, `natural-compare`, `node-releases`, `obug`, `optionator`, `p-limit`, `p-locate`, `parse5`, `parse5-parser-stream`, `path-exists`, `path-key`, `picomatch`, `postcss`, `prelude-ls`, `pretty-format`, `punycode`, `qified`, `react`, `react-dom`, `react-is`, `react-router`, `react-router-dom`, `rolldown`, `scheduler`, `set-cookie-parser`, `shebang-command`, `shebang-regex`, `std-env`, `tailwindcss`, `tapable`, `tinybench`, `tinyexec`, `tinyglobby`, `tldts`, `tldts-core`, `tr46`, `ts-api-utils`, `type-check`, `typescript-eslint`, `undici`, `undici-types`, `update-browserslist-db`, `vite`, `vitest`, `w3c-xmlserializer`, `whatwg-mimetype`, `whatwg-url`, `why-is-node-running`, `word-wrap`, `xmlchars`, `yocto-queue`, `zod`, `zod-validation-error`
- **MPL-2.0** — `lightningcss`, `lightningcss-android-arm64`, `lightningcss-darwin-arm64`, `lightningcss-darwin-x64`, `lightningcss-freebsd-x64`, `lightningcss-linux-arm-gnueabihf`, `lightningcss-linux-arm64-gnu`, `lightningcss-linux-arm64-musl`, `lightningcss-linux-x64-gnu`, `lightningcss-linux-x64-musl`, `lightningcss-win32-arm64-msvc`, `lightningcss-win32-x64-msvc`
- **OFL-1.1** — `@fontsource-variable/inter`

Conditional metadata includes [httpx2-jsfetch](https://pypi.org/project/httpx2-jsfetch/). The Linux development image omits this package and Windows-only colorama.

## Inter license text

```text
Copyright 2020 The Inter Project Authors (https://github.com/rsms/inter)

This Font Software is licensed under the SIL Open Font License, Version 1.1.
This license is copied below, and is also available with a FAQ at:
https://scripts.sil.org/OFL


-----------------------------------------------------------
SIL OPEN FONT LICENSE Version 1.1 - 26 February 2007
-----------------------------------------------------------

PREAMBLE
The goals of the Open Font License (OFL) are to stimulate worldwide
development of collaborative font projects, to support the font creation
efforts of academic and linguistic communities, and to provide a free and
open framework in which fonts may be shared and improved in partnership
with others.

The OFL allows the licensed fonts to be used, studied, modified and
redistributed freely as long as they are not sold by themselves. The
fonts, including any derivative works, can be bundled, embedded,
redistributed and/or sold with any software provided that any reserved
names are not used by derivative works. The fonts and derivatives,
however, cannot be released under any other type of license. The
requirement for fonts to remain under this license does not apply
to any document created using the fonts or their derivatives.

DEFINITIONS
"Font Software" refers to the set of files released by the Copyright
Holder(s) under this license and clearly marked as such. This may
include source files, build scripts and documentation.

"Reserved Font Name" refers to any names specified as such after the
copyright statement(s).

"Original Version" refers to the collection of Font Software components as
distributed by the Copyright Holder(s).

"Modified Version" refers to any derivative made by adding to, deleting,
or substituting -- in part or in whole -- any of the components of the
Original Version, by changing formats or by porting the Font Software to a
new environment.

"Author" refers to any designer, engineer, programmer, technical
writer or other person who contributed to the Font Software.

PERMISSION & CONDITIONS
Permission is hereby granted, free of charge, to any person obtaining
a copy of the Font Software, to use, study, copy, merge, embed, modify,
redistribute, and sell modified and unmodified copies of the Font
Software, subject to the following conditions:

1) Neither the Font Software nor any of its individual components,
in Original or Modified Versions, may be sold by itself.

2) Original or Modified Versions of the Font Software may be bundled,
redistributed and/or sold with any software, provided that each copy
contains the above copyright notice and this license. These can be
included either as stand-alone text files, human-readable headers or
in the appropriate machine-readable metadata fields within text or
binary files as long as those fields can be easily viewed by the user.

3) No Modified Version of the Font Software may use the Reserved Font
Name(s) unless explicit written permission is granted by the corresponding
Copyright Holder. This restriction only applies to the primary font name as
presented to the users.

4) The name(s) of the Copyright Holder(s) or the Author(s) of the Font
Software shall not be used to promote, endorse or advertise any
Modified Version, except to acknowledge the contribution(s) of the
Copyright Holder(s) and the Author(s) or with their explicit written
permission.

5) The Font Software, modified or unmodified, in part or in whole,
must be distributed entirely under this license, and must not be
distributed under any other license. The requirement for fonts to
remain under this license does not apply to any document created
using the Font Software.

TERMINATION
This license becomes null and void if any of the above conditions are
not met.

DISCLAIMER
THE FONT SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO ANY WARRANTIES OF
MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT
OF COPYRIGHT, PATENT, TRADEMARK, OR OTHER RIGHT. IN NO EVENT SHALL THE
COPYRIGHT HOLDER BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY,
INCLUDING ANY GENERAL, SPECIAL, INDIRECT, INCIDENTAL, OR CONSEQUENTIAL
DAMAGES, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
FROM, OUT OF THE USE OR INABILITY TO USE THE FONT SOFTWARE OR FROM
OTHER DEALINGS IN THE FONT SOFTWARE.
```

## Lucide and Feather license text

```text
ISC License

Copyright (c) 2026 Lucide Icons and Contributors

Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.

---

The following Lucide icons are derived from the Feather project:

airplay, alert-circle, alert-octagon, alert-triangle, aperture, arrow-down-circle, arrow-down-left, arrow-down-right, arrow-down, arrow-left-circle, arrow-left, arrow-right-circle, arrow-right, arrow-up-circle, arrow-up-left, arrow-up-right, arrow-up, at-sign, calendar, cast, check, chevron-down, chevron-left, chevron-right, chevron-up, chevrons-down, chevrons-left, chevrons-right, chevrons-up, circle, clipboard, clock, code, columns, command, compass, corner-down-left, corner-down-right, corner-left-down, corner-left-up, corner-right-down, corner-right-up, corner-up-left, corner-up-right, crosshair, database, divide-circle, divide-square, dollar-sign, download, external-link, feather, frown, hash, headphones, help-circle, info, italic, key, layout, life-buoy, link-2, link, loader, lock, log-in, log-out, maximize, meh, minimize, minimize-2, minus-circle, minus-square, minus, monitor, moon, more-horizontal, more-vertical, move, music, navigation-2, navigation, octagon, pause-circle, percent, plus-circle, plus-square, plus, power, radio, rss, search, server, share, shopping-bag, sidebar, smartphone, smile, square, table-2, tablet, target, terminal, trash-2, trash, triangle, tv, type, upload, x-circle, x-octagon, x-square, x, zoom-in, zoom-out

The MIT License (MIT) (for the icons listed above)

Copyright (c) 2013-present Cole Bemis

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
