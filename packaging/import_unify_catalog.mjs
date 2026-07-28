// SPDX-License-Identifier: AGPL-3.0-only
/**
 * Generate RP Arena's runtime provider/model catalog from a checked-out copy of
 * smallmain/vscode-unify-chat-provider.
 *
 * The upstream catalog is TypeScript and imports VS Code-only modules.  This
 * script transpiles only the pure catalog files, replaces the two host helpers
 * with deterministic stand-ins, executes upstream's own model-normalization
 * functions, and writes a runtime-only JSON snapshot.
 *
 * Usage:
 *   node packaging/import_unify_catalog.mjs <upstream-checkout> [output.json]
 */

import {execFileSync} from 'node:child_process'
import {
  mkdtempSync,
  mkdirSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from 'node:fs'
import {tmpdir} from 'node:os'
import {dirname, join, resolve} from 'node:path'
import {pathToFileURL} from 'node:url'

import ts from 'typescript'

const EXPECTED_REPOSITORY = 'smallmain/vscode-unify-chat-provider'
const EXPECTED_COMMIT = '834a9df34d9e172d7bf9e37182073da5793beef5'
const EXPECTED_PROVIDER_COUNT = 71
const EXPECTED_MODEL_COUNT = 353

const projectRoot = resolve(import.meta.dirname, '..')
const upstreamRoot = process.argv[2] ? resolve(process.argv[2]) : ''
const outputPath = process.argv[3]
  ? resolve(process.argv[3])
  : join(projectRoot, 'catalog', 'unify_chat_catalog.json')

if (!upstreamRoot) {
  throw new Error('缺少 upstream checkout 路径')
}

const commit = execFileSync(
  'git',
  ['-C', upstreamRoot, 'rev-parse', 'HEAD'],
  {encoding: 'utf8'},
).trim()
if (commit !== EXPECTED_COMMIT) {
  throw new Error(`upstream commit 不匹配: expected ${EXPECTED_COMMIT}, got ${commit}`)
}

const license = readFileSync(join(upstreamRoot, 'LICENSE'), 'utf8')
if (!license.startsWith('MIT License') || !license.includes('Copyright (c) 2025 SmallMain')) {
  throw new Error('无法确认 upstream MIT 许可证与版权声明')
}

const buildRoot = mkdtempSync(join(tmpdir(), 'rp-arena-unify-catalog-'))

function transpile(relativePath, outputName, transform = source => source) {
  const source = transform(readFileSync(join(upstreamRoot, relativePath), 'utf8'))
  const result = ts.transpileModule(source, {
    compilerOptions: {
      target: ts.ScriptTarget.ES2022,
      module: ts.ModuleKind.ESNext,
      moduleResolution: ts.ModuleResolutionKind.Bundler,
      verbatimModuleSyntax: false,
      isolatedModules: true,
    },
    fileName: relativePath,
    reportDiagnostics: true,
  })
  const errors = (result.diagnostics || []).filter(
    diagnostic => diagnostic.category === ts.DiagnosticCategory.Error,
  )
  if (errors.length) {
    const host = {
      getCanonicalFileName: fileName => fileName,
      getCurrentDirectory: () => upstreamRoot,
      getNewLine: () => '\n',
    }
    throw new Error(ts.formatDiagnostics(errors, host))
  }
  writeFileSync(join(buildRoot, outputName), result.outputText, 'utf8')
}

writeFileSync(
  join(buildRoot, 'i18n.mjs'),
  "export function t(value) { return String(value) }\n",
  'utf8',
)
writeFileSync(
  join(buildRoot, 'client-utils.mjs'),
  String.raw`
function escapeRegExp(value) {
  return value.replace(/[.*+?^\x24{}()|[\]\\]/g, '\\$&')
}

export function matchProvider(url, pattern) {
  if (pattern instanceof RegExp) return pattern.test(url)
  const raw = String(pattern)
  const wildcard = raw.includes('*')
  const expression = escapeRegExp(raw).replace(/\\\*/g, '.*')
  if (wildcard) return new RegExp('^' + expression + '(?:/.*)?$', 'i').test(url)
  if (/^https?:\/\//i.test(raw)) {
    return url === raw || url.startsWith(raw.endsWith('/') ? raw : raw + '/')
  }
  try {
    return new URL(url).hostname === raw || new URL(url).hostname.endsWith('.' + raw)
  } catch {
    return url.includes(raw)
  }
}
`.trimStart(),
  'utf8',
)

transpile('src/model-capabilities.ts', 'model-capabilities.mjs')
transpile(
  'src/well-known/preset-templates.ts',
  'preset-templates.mjs',
  source => source.replace("from '../i18n'", "from './i18n.mjs'"),
)
transpile(
  'src/well-known/models.ts',
  'models.mjs',
  source => source
    .replace("from '../client/utils'", "from './client-utils.mjs'")
    .replace("from './preset-templates'", "from './preset-templates.mjs'")
    .replace("from '../model-capabilities'", "from './model-capabilities.mjs'"),
)
transpile(
  'src/well-known/providers.ts',
  'providers.mjs',
  source => source
    .replace(/\s*WellKnownModelId,\r?\n/, '')
    .replace("from './models'", "from './models.mjs'"),
)

function slugify(value, index, used) {
  const base = String(value)
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '') || `provider-${index + 1}`
  let key = base
  let suffix = 2
  while (used.has(key)) key = `${base}-${suffix++}`
  used.add(key)
  return key
}

function jsonReplacer(_key, value) {
  if (value instanceof RegExp) {
    return {$kind: 'regexp', source: value.source, flags: value.flags}
  }
  if (typeof value === 'function') {
    return {$kind: 'function', name: value.name || 'anonymous', source: value.toString()}
  }
  return value
}

function toJsonValue(value) {
  return JSON.parse(JSON.stringify(value, jsonReplacer))
}

try {
  const modelsModule = await import(
    `${pathToFileURL(join(buildRoot, 'models.mjs')).href}?commit=${commit}`
  )
  const providersModule = await import(
    `${pathToFileURL(join(buildRoot, 'providers.mjs')).href}?commit=${commit}`
  )

  const sourceModels = [...modelsModule.WELL_KNOWN_MODELS]
  const sourceProviders = [...providersModule.WELL_KNOWN_PROVIDERS]
  if (sourceProviders.length !== EXPECTED_PROVIDER_COUNT) {
    throw new Error(
      `provider 数量不匹配: expected ${EXPECTED_PROVIDER_COUNT}, got ${sourceProviders.length}`,
    )
  }
  if (sourceModels.length !== EXPECTED_MODEL_COUNT) {
    throw new Error(
      `model 数量不匹配: expected ${EXPECTED_MODEL_COUNT}, got ${sourceModels.length}`,
    )
  }

  const modelRecords = sourceModels.map(model => {
    const aliases = modelsModule.getAlternativeIds(model)
    const {overrides, ...config} = model
    return toJsonValue({
      ...config,
      aliases,
      provider_overrides: (overrides || []).filter(value => typeof value !== 'string'),
    })
  })

  const usedKeys = new Set()
  const providerRecords = sourceProviders.map((provider, index) => {
    const effectiveModels = providersModule.resolveProviderModels(provider)
    const {models: declaredModels, ...config} = provider
    return toJsonValue({
      key: slugify(provider.name, index, usedKeys),
      ...config,
      auth_types: provider.authTypes || ['api-key'],
      model_ids: [...declaredModels],
      models: effectiveModels,
    })
  })

  const providerTypes = [...new Set(providerRecords.map(provider => provider.type))].sort()
  const catalog = {
    schema: 1,
    source: {
      repository: EXPECTED_REPOSITORY,
      url: `https://github.com/${EXPECTED_REPOSITORY}`,
      commit,
      license: 'MIT',
      copyright: 'Copyright (c) 2025 SmallMain',
    },
    counts: {
      providers: providerRecords.length,
      models: modelRecords.length,
      declared_provider_models: providerRecords.reduce(
        (count, provider) => count + provider.model_ids.length,
        0,
      ),
    },
    provider_types: providerTypes,
    providers: providerRecords,
    models: modelRecords,
  }

  mkdirSync(dirname(outputPath), {recursive: true})
  writeFileSync(outputPath, `${JSON.stringify(catalog, null, 2)}\n`, 'utf8')
  console.log(
    `Generated ${outputPath}: ${catalog.counts.providers} providers, ` +
    `${catalog.counts.models} models, ${providerTypes.length} provider types.`,
  )
} finally {
  rmSync(buildRoot, {recursive: true, force: true})
}
