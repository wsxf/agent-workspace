#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

if ! command -v node >/dev/null 2>&1; then
  printf '错误: install.sh 需要 Node.js 18 或更高版本。\n' >&2
  exit 1
fi

exec node --input-type=module - "$ROOT" "$@" <<'NODE'
import fs from 'node:fs';
import path from 'node:path';
import {spawnSync} from 'node:child_process';
import {isDeepStrictEqual} from 'node:util';

const PLATFORMS = ['claude', 'codex', 'comate'];
const TARGETS = [
  {name: 'claude', executable: 'claude', platform: 'claude'},
  {name: 'ducc', executable: 'ducc', platform: 'claude', acceptsUsername: true},
  {name: 'codex', executable: 'codex', platform: 'codex'},
  {name: 'ducx', executable: 'ducx', platform: 'codex', acceptsUsername: true, shellWrapped: true},
];
const BRIDGES = {
  claude: [['.claude/agents', '../agents'], ['.claude/skills', '../skills']],
  codex: [['.codex/agents', '../agents'], ['.agents/skills', '../skills']],
  comate: [['.comate/agents', '../agents'], ['.comate/skills', '../skills']],
};

const [rootArgument, ...argv] = process.argv.slice(2);
const root = path.resolve(rootArgument || '.');

function usage() {
  return `Agent workspace installer

Usage:
  bash install.sh [--platform <list>] [--dry-run] [--no-runtime] [--username <name>]

Flags:
  --platform <list>  claude, codex, comate, or a comma-separated list.
  --dry-run          Validate and print planned changes without writing.
  --no-runtime       Do not call Claude, Codex, ducc, or ducx plugin commands.
  --username <name>  Explicit account for ducc and ducx.
  -h, --help         Show this help.
`;
}

function parseArgs(args) {
  const options = {
    platforms: [...PLATFORMS],
    dryRun: false,
    runtime: true,
    username: '',
  };
  for (let index = 0; index < args.length; index += 1) {
    const arg = args[index];
    if (arg === '-h' || arg === '--help') {
      process.stdout.write(usage());
      process.exit(0);
    }
    if (arg === '--dry-run') {
      options.dryRun = true;
      continue;
    }
    if (arg === '--no-runtime') {
      options.runtime = false;
      continue;
    }
    if (arg === '--platform' || arg.startsWith('--platform=')) {
      const value = arg === '--platform' ? args[++index] : arg.slice('--platform='.length);
      if (!value || value.startsWith('--')) {
        throw new Error('`--platform` requires a value');
      }
      options.platforms = [...new Set(value.split(',').map(item => item.trim()).filter(Boolean))];
      continue;
    }
    if (arg === '--username' || arg.startsWith('--username=')) {
      const value = arg === '--username' ? args[++index] : arg.slice('--username='.length);
      if (!value || value.startsWith('--')) {
        throw new Error('`--username` requires a value');
      }
      options.username = value.trim();
      continue;
    }
    throw new Error(`unknown flag "${arg}"`);
  }
  for (const platform of options.platforms) {
    if (!PLATFORMS.includes(platform)) {
      throw new Error(`unsupported platform "${platform}"`);
    }
  }
  return options;
}

function relative(filePath) {
  return path.relative(root, filePath).split(path.sep).join('/');
}

function ensureDirectory(directory, options, report) {
  if (fs.existsSync(directory)) {
    if (!fs.statSync(directory).isDirectory()) {
      report.conflicts.push(`${relative(directory)} is not a directory`);
    }
    return;
  }
  report.changes.push(`create directory ${relative(directory)}`);
  if (!options.dryRun) {
    fs.mkdirSync(directory, {recursive: true});
  }
}

function ensureLink(linkPath, target, options, report) {
  const expected = path.resolve(path.dirname(linkPath), target);
  try {
    const stat = fs.lstatSync(linkPath);
    if (stat.isSymbolicLink() &&
        path.resolve(path.dirname(linkPath), fs.readlinkSync(linkPath)) === expected) {
      return;
    }
    report.conflicts.push(`${relative(linkPath)} already exists and is not the expected link`);
    return;
  } catch (error) {
    if (error.code !== 'ENOENT') {
      throw error;
    }
  }
  report.changes.push(`link ${relative(linkPath)} -> ${target}`);
  if (!options.dryRun) {
    fs.mkdirSync(path.dirname(linkPath), {recursive: true});
    fs.symlinkSync(target, linkPath, 'dir');
  }
}

function readJson(filePath, label, report) {
  if (!fs.existsSync(filePath)) {
    return null;
  }
  try {
    return JSON.parse(fs.readFileSync(filePath, 'utf8'));
  } catch (error) {
    report.conflicts.push(`${label} is invalid JSON: ${relative(filePath)}: ${error.message}`);
    return null;
  }
}

function assertLocalTarget(targetPath, report) {
  let current = root;
  const relativeTarget = path.relative(root, targetPath);
  const parts = relativeTarget.split(path.sep);
  for (let index = 0; index < parts.length; index += 1) {
    current = path.join(current, parts[index]);
    let stat;
    try {
      stat = fs.lstatSync(current);
    } catch (error) {
      if (error.code === 'ENOENT') {
        break;
      }
      throw error;
    }
    if (stat.isSymbolicLink()) {
      report.conflicts.push(`${relative(current)} must not be a symbolic link`);
      return false;
    }
    if (index === parts.length - 1 && !stat.isFile()) {
      report.conflicts.push(`${relative(current)} must be a regular file`);
      return false;
    }
  }
  return true;
}

function mergeJsonMcp(platform, sourcePath, targetPath, options, report) {
  const source = readJson(sourcePath, `${platform} MCP source`, report);
  if (!source) {
    return;
  }
  if (!source.mcpServers || typeof source.mcpServers !== 'object' ||
      Array.isArray(source.mcpServers)) {
    report.conflicts.push(`${relative(sourcePath)} must define an mcpServers object`);
    return;
  }
  if (!assertLocalTarget(targetPath, report)) {
    return;
  }
  const target = fs.existsSync(targetPath)
    ? readJson(targetPath, `${platform} runtime MCP`, report)
    : {};
  if (!target) {
    return;
  }
  if (target.mcpServers !== undefined &&
      (!target.mcpServers || typeof target.mcpServers !== 'object' ||
       Array.isArray(target.mcpServers))) {
    report.conflicts.push(`${relative(targetPath)} has a non-object mcpServers value`);
    return;
  }
  const next = structuredClone(target);
  next.mcpServers ||= {};
  let changed = false;
  for (const [name, config] of Object.entries(source.mcpServers)) {
    if (Object.hasOwn(next.mcpServers, name)) {
      if (!isDeepStrictEqual(next.mcpServers[name], config)) {
        report.conflicts.push(`${relative(targetPath)} already defines a different MCP server: ${name}`);
      }
      continue;
    }
    next.mcpServers[name] = structuredClone(config);
    changed = true;
  }
  if (!changed) {
    return;
  }
  report.changes.push(`merge MCP configuration into ${relative(targetPath)}`);
  if (!options.dryRun) {
    fs.mkdirSync(path.dirname(targetPath), {recursive: true});
    fs.writeFileSync(targetPath, `${JSON.stringify(next, null, 2)}\n`);
  }
}

function decodeTomlKey(raw) {
  if (raw.startsWith('"')) {
    try {
      return JSON.parse(raw);
    } catch {
      return '';
    }
  }
  if (raw.startsWith("'")) {
    return raw.slice(1, -1);
  }
  return raw;
}

function tomlMcpSections(text) {
  const lines = text.split(/\r?\n/);
  const sections = new Map();
  let currentName = '';
  let currentLines = [];
  const flush = () => {
    if (currentName) {
      sections.set(currentName, currentLines.join('\n').trim());
    }
    currentName = '';
    currentLines = [];
  };
  for (const line of lines) {
    const header = line.match(
      /^\s*\[\s*mcp_servers\.((?:"(?:\\.|[^"\\])*"|'[^']*'|[A-Za-z0-9_-]+))(?:\.[^\]]+)?\s*\]\s*$/,
    );
    if (header) {
      const name = decodeTomlKey(header[1]);
      if (!name) {
        flush();
        continue;
      }
      if (currentName && currentName !== name) {
        flush();
      }
      currentName = name;
      currentLines.push(line);
      continue;
    }
    if (/^\s*\[/.test(line)) {
      flush();
      continue;
    }
    if (currentName) {
      currentLines.push(line);
    }
  }
  flush();
  return sections;
}

function normalizeTomlSection(value) {
  return value
    .split(/\r?\n/)
    .map(line => line.trimEnd())
    .filter(line => line.trim() && !line.trimStart().startsWith('#'))
    .join('\n');
}

function validateTomlSyntax(text, filePath, report) {
  let quote = '';
  let escaped = false;
  let squareDepth = 0;
  let curlyDepth = 0;
  for (const character of text) {
    if (quote === '"') {
      if (escaped) {
        escaped = false;
      } else if (character === '\\') {
        escaped = true;
      } else if (character === '"') {
        quote = '';
      }
      continue;
    }
    if (quote === "'") {
      if (character === "'") {
        quote = '';
      }
      continue;
    }
    if (character === '"' || character === "'") {
      quote = character;
    } else if (character === '[') {
      squareDepth += 1;
    } else if (character === ']') {
      squareDepth -= 1;
    } else if (character === '{') {
      curlyDepth += 1;
    } else if (character === '}') {
      curlyDepth -= 1;
    }
    if (squareDepth < 0 || curlyDepth < 0) {
      break;
    }
  }
  if (quote || escaped || squareDepth !== 0 || curlyDepth !== 0) {
    report.conflicts.push(`${relative(filePath)} is not valid TOML`);
    return false;
  }
  return true;
}

function mergeCodexMcp(sourcePath, targetPath, options, report) {
  if (!fs.existsSync(sourcePath)) {
    return;
  }
  const sourceText = fs.readFileSync(sourcePath, 'utf8');
  if (!validateTomlSyntax(sourceText, sourcePath, report) ||
      !assertLocalTarget(targetPath, report)) {
    return;
  }
  const sourceSections = tomlMcpSections(sourceText);
  if (sourceSections.size === 0) {
    return;
  }
  const targetText = fs.existsSync(targetPath) ? fs.readFileSync(targetPath, 'utf8') : '';
  if (!validateTomlSyntax(targetText, targetPath, report)) {
    return;
  }
  const targetSections = tomlMcpSections(targetText);
  const additions = [];
  for (const [name, section] of sourceSections) {
    if (!targetSections.has(name)) {
      additions.push(section);
      continue;
    }
    if (normalizeTomlSection(targetSections.get(name)) !== normalizeTomlSection(section)) {
      report.conflicts.push(`${relative(targetPath)} already defines a different MCP server: ${name}`);
    }
  }
  if (additions.length === 0) {
    return;
  }
  report.changes.push(`merge MCP configuration into ${relative(targetPath)}`);
  if (!options.dryRun) {
    fs.mkdirSync(path.dirname(targetPath), {recursive: true});
    const separator = targetText.trim() ? '\n\n' : '';
    fs.writeFileSync(targetPath, `${targetText.trimEnd()}${separator}${additions.join('\n\n')}\n`);
  }
}

function pathWithin(parent, child) {
  const value = path.relative(parent, child);
  return value === '' || (!value.startsWith(`..${path.sep}`) && value !== '..' && !path.isAbsolute(value));
}

function marketplaceManifest(platform, marketplaceRoot) {
  return platform === 'claude'
    ? path.join(marketplaceRoot, '.claude-plugin', 'marketplace.json')
    : path.join(marketplaceRoot, '.agents', 'plugins', 'marketplace.json');
}

function pluginSource(entry, marketplaceRoot) {
  const source = entry?.source;
  const value = typeof source === 'string'
    ? source
    : source && typeof source === 'object' && ['local', 'directory'].includes(source.source)
      ? source.path
      : '';
  return value ? path.resolve(marketplaceRoot, value) : '';
}

function discoverMarketplaces(platform, report) {
  const sourceRoot = path.join(root, 'plugins', platform);
  if (!fs.existsSync(sourceRoot)) {
    return [];
  }
  const candidates = [];
  if (fs.existsSync(marketplaceManifest(platform, sourceRoot))) {
    candidates.push(sourceRoot);
  }
  for (const entry of fs.readdirSync(sourceRoot, {withFileTypes: true})) {
    if (!entry.name.startsWith('.') && entry.isDirectory()) {
      const candidate = path.join(sourceRoot, entry.name);
      if (fs.existsSync(marketplaceManifest(platform, candidate))) {
        candidates.push(candidate);
      }
    }
  }
  const seenMarkets = new Set();
  const markets = [];
  for (const marketplaceRoot of candidates.sort()) {
    const manifestPath = marketplaceManifest(platform, marketplaceRoot);
    const manifest = readJson(manifestPath, `${platform} marketplace`, report);
    if (!manifest) {
      continue;
    }
    if (typeof manifest.name !== 'string' || !manifest.name.trim() ||
        !Array.isArray(manifest.plugins)) {
      report.conflicts.push(`${relative(manifestPath)} must define name and plugins`);
      continue;
    }
    if (seenMarkets.has(manifest.name)) {
      report.conflicts.push(`${platform} marketplace name is duplicated: ${manifest.name}`);
      continue;
    }
    seenMarkets.add(manifest.name);
    const pluginNames = [];
    for (const entry of manifest.plugins) {
      const name = typeof entry?.name === 'string' ? entry.name.trim() : '';
      if (!name) {
        report.conflicts.push(`${relative(manifestPath)} contains a plugin without a name`);
        continue;
      }
      const source = pluginSource(entry, marketplaceRoot);
      if (source) {
        let insideMarketplace = false;
        if (fs.existsSync(source)) {
          const realMarketplaceRoot = fs.realpathSync(marketplaceRoot);
          const realSource = fs.realpathSync(source);
          insideMarketplace = pathWithin(realMarketplaceRoot, realSource) &&
            fs.statSync(realSource).isDirectory();
        }
        if (!insideMarketplace) {
          report.conflicts.push(`${relative(manifestPath)} has an invalid local source for plugin ${name}`);
          continue;
        }
      }
      pluginNames.push(name);
    }
    markets.push({name: manifest.name, root: marketplaceRoot, pluginNames});
  }
  return markets;
}

function installComatePlugins(options, report) {
  const sourceRoot = path.join(root, 'plugins', 'comate');
  if (!fs.existsSync(sourceRoot)) {
    return;
  }
  for (const entry of fs.readdirSync(sourceRoot, {withFileTypes: true})) {
    if (entry.name.startsWith('.') || !entry.isDirectory()) {
      continue;
    }
    const source = path.join(sourceRoot, entry.name);
    const manifestPath = path.join(source, 'plugin.json');
    const manifest = readJson(manifestPath, 'Comate plugin manifest', report);
    if (!manifest) {
      continue;
    }
    if (manifest.name !== entry.name || typeof manifest.version !== 'string' || !manifest.version) {
      report.conflicts.push(`${relative(manifestPath)} must define matching name and a version`);
      continue;
    }
    const target = path.join(root, '.comate', 'plugins', entry.name);
    ensureLink(target, path.relative(path.dirname(target), source), options, report);
  }
}

function commandAvailable(target) {
  const direct = spawnSync(
    'sh',
    ['-c', 'command -v "$1" >/dev/null 2>&1', 'workspace-install', target.executable],
    {stdio: 'ignore'},
  );
  if (direct.status === 0) {
    return true;
  }
  return target.shellWrapped &&
    spawnSync('zsh', ['-lc', `command -v ${target.executable} >/dev/null 2>&1`], {stdio: 'ignore'}).status === 0;
}

function runRuntime(target, args, username) {
  const invocation = target.acceptsUsername && username
    ? ['--username', username, ...args]
    : args;
  const direct = spawnSync(
    'sh',
    ['-c', 'command -v "$1" >/dev/null 2>&1', 'workspace-install', target.executable],
    {stdio: 'ignore'},
  ).status === 0;
  const result = target.shellWrapped && !direct
    ? spawnSync(
      'zsh',
      ['-lc', `exec ${target.executable} "$@"`, `workspace-${target.name}`, ...invocation],
      {cwd: root, encoding: 'utf8'},
    )
    : spawnSync(target.executable, invocation, {cwd: root, encoding: 'utf8'});
  return {
    ok: result.status === 0,
    output: `${result.stdout || ''}${result.stderr || ''}`.trim(),
  };
}

function installRuntimeMarketplaces(target, markets, options, report) {
  if (markets.length === 0 || !options.runtime) {
    return;
  }
  if (!commandAvailable(target)) {
    report.warnings.push(`${target.executable} is unavailable; skipped ${target.name} plugin installation`);
    return;
  }
  if (options.dryRun) {
    report.changes.push(`install ${target.name} plugins from ${markets.length} marketplace(s)`);
    return;
  }
  for (const market of markets) {
    const addArgs = target.platform === 'claude'
      ? ['plugin', 'marketplace', 'add', market.root, '--scope', 'project']
      : ['plugin', 'marketplace', 'add', market.root, '--json'];
    const added = runRuntime(target, addArgs, options.username);
    if (!added.ok) {
      report.conflicts.push(`${target.name} failed to register marketplace ${market.name}: ${added.output}`);
      continue;
    }
    for (const pluginName of market.pluginNames) {
      const pluginId = `${pluginName}@${market.name}`;
      const installArgs = target.platform === 'claude'
        ? ['plugin', 'install', pluginId, '--scope', 'project']
        : ['plugin', 'add', pluginId, '--json'];
      const installed = runRuntime(target, installArgs, options.username);
      if (!installed.ok) {
        report.conflicts.push(`${target.name} failed to install ${pluginId}: ${installed.output}`);
      } else {
        report.changes.push(`installed ${pluginId} for ${target.name}`);
      }
    }
  }
}

function install(options) {
  const report = {changes: [], warnings: [], conflicts: []};
  for (const directory of [
    'agents', 'skills', 'docs', 'repos', 'plugins', 'mcps',
    '.agents', '.claude', '.codex', '.comate',
  ]) {
    ensureDirectory(path.join(root, directory), options, report);
  }
  ensureLink(path.join(root, 'CLAUDE.md'), 'AGENTS.md', options, report);
  for (const platform of options.platforms) {
    for (const [linkPath, target] of BRIDGES[platform]) {
      ensureLink(path.join(root, linkPath), target, options, report);
    }
  }

  if (options.platforms.includes('claude')) {
    mergeJsonMcp(
      'claude',
      path.join(root, 'mcps', 'claude', 'mcp.json'),
      path.join(root, '.mcp.json'),
      options,
      report,
    );
  }
  if (options.platforms.includes('codex')) {
    mergeCodexMcp(
      path.join(root, 'mcps', 'codex', 'config.toml'),
      path.join(root, '.codex', 'config.toml'),
      options,
      report,
    );
  }
  if (options.platforms.includes('comate')) {
    mergeJsonMcp(
      'comate',
      path.join(root, 'mcps', 'comate', 'mcp.json'),
      path.join(root, '.comate', 'mcp.json'),
      options,
      report,
    );
    installComatePlugins(options, report);
  }

  const markets = new Map();
  for (const platform of ['claude', 'codex']) {
    if (options.platforms.includes(platform)) {
      markets.set(platform, discoverMarketplaces(platform, report));
    }
  }
  if (report.conflicts.length === 0) {
    for (const target of TARGETS.filter(item => options.platforms.includes(item.platform))) {
      installRuntimeMarketplaces(target, markets.get(target.platform) || [], options, report);
    }
  }
  return report;
}

try {
  const options = parseArgs(argv);
  const report = install(options);
  for (const change of report.changes) {
    console.log(`[${options.dryRun ? 'dry-run' : 'done'}] ${change}`);
  }
  for (const warning of report.warnings) {
    console.warn(`[warn] ${warning}`);
  }
  for (const conflict of report.conflicts) {
    console.error(`[conflict] ${conflict}`);
  }
  if (report.conflicts.length > 0) {
    process.exit(1);
  }
  console.log(options.dryRun ? '检查完成，未写入文件。' : '安装完成。');
} catch (error) {
  console.error(`错误: ${error.message}`);
  process.exit(1);
}
NODE
