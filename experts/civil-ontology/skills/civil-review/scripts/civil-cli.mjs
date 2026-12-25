#!/usr/bin/env node
// 民事法律关系本体查询 CLI：从 references/ontology 读取只读数据，供 WorkBuddy 专家通过 Bash 调用。
import fs from 'node:fs';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import {analyzeCase} from './lib/analysis.mjs';
import {makeCounselReport} from './lib/counsel-view.mjs';
import {makeReport} from './lib/report-view.mjs';
import {generateLegalReport, reviseContract} from './lib/word-tools.mjs';
import {caseOpeningFields, civilOpeningDescription} from './lib/case-intake.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const dataDir = path.resolve(here, '../references/ontology');

function readJson(name) {
  return JSON.parse(fs.readFileSync(path.join(dataDir, name), 'utf8'));
}

function usage() {
  return `用法:
  civil-cli.mjs ontology [term]
  civil-cli.mjs statute <query>
  civil-cli.mjs methods [--kind <类型>] [--domain <领域>]
  civil-cli.mjs method <title>
  civil-cli.mjs company search <query> [--section <范围>] [--offset <n>]
  civil-cli.mjs company card <id>
  civil-cli.mjs fields
  civil-cli.mjs analyze <packet.json>
  civil-cli.mjs counsel <packet.json> [--out <dir>]
  civil-cli.mjs report <packet.json> [--out <dir>]
  civil-cli.mjs word <packet.json> <review.json> <out.docx>
  civil-cli.mjs revise <source.docx> <packet.json> <changes.json> <out.docx>
`;
}

function parseFlags(args) {
  const flags = {};
  const rest = [];
  for (let i = 0; i < args.length; i += 1) {
    const arg = args[i];
    if (arg.startsWith('--')) {
      const key = arg.slice(2);
      const value = args[i + 1];
      if (value === undefined || value.startsWith('--')) {
        throw new Error(`参数 --${key} 缺少值`);
      }
      flags[key] = value;
      i += 1;
    } else {
      rest.push(arg);
    }
  }
  return {flags, rest};
}

function cmdOntology(args) {
  const model = readJson('model.json');
  const key = args.join(' ').trim();
  const rows = model.relations.filter((r) => !key || r.some((v) => v.includes(key)));
  const lines = [];
  lines.push(`# ${model.version}`);
  if (!rows.length) {
    lines.push('没有对应关系，请换用法律概念。');
  } else {
    for (const [from, rel, to] of rows) {
      lines.push(`${from} — ${rel} — ${to}`);
    }
  }
  if (!key) {
    lines.push('');
    lines.push('请求权核对要点：' + model.requiredForClaim.join('、'));
  }
  return lines.join('\n');
}

function cmdStatute(args) {
  const query = args.join(' ').trim();
  if (!query) throw new Error('请输入条号或法律用语。');
  const rows = readJson('code.json');
  const number = query.match(/^(?:第)?(\d+)(?:条)?$/)?.[1];
  const hits = rows
    .filter((a) => (number
      ? a.number === Number(number)
      : a.label === query || a.text.includes(query) || a.chapter.includes(query)))
    .slice(0, 8);
  if (!hits.length) {
    return '尚未找到相应条文，请核对条号或查询权威法律法规数据库。';
  }
  return hits.map((a) => `**《中华人民共和国民法典》${a.label}**\n\n${a.text}`).join('\n\n');
}

function loadMethods() {
  const bytes = fs.readFileSync(path.join(dataDir, 'approved-methods.json'));
  const receipt = readJson('method-approval.json');
  const digest = createHash('sha256').update(bytes).digest('hex');
  if (digest !== receipt.snapshotSha256) {
    throw new Error('正式审查方法已偏离确认版本，请核对留档。');
  }
  const rows = JSON.parse(bytes.toString('utf8'));
  const titles = new Set(rows.map((r) => r.title));
  if (rows.length !== receipt.count || titles.size !== rows.length) {
    throw new Error('正式审查方法的数量或标题与确认记录不符。');
  }
  return {rows, receipt};
}

function methodDetail(r) {
  const {claim = {}, details = []} = r;
  const claimFields = [
    ['请求权人与相对人', claim.parties],
    ['主张的法律效果', claim.effect],
    ['成立条件', claim.conditions],
    ['可对照的民法典条文', claim.comparableLaw?.join('、')],
  ];
  return [
    `**${r.title}**`,
    [r.kind, r.domain].filter(Boolean).join(' · '),
    '来源　' + [r.source, r.locator].filter(Boolean).join('，'),
    r.url ? `[查阅 ${r.source} 公开原文](${r.url})` : '',
    r.quote ? `来源原文　「${r.quote}」` : '',
    r.relation ? `问题所涉关系　${r.relation}` : '',
    r.scope ? `适用前提　${r.scope}` : '',
    ...details,
    ...claimFields
      .filter(([, value]) => value && !details.some((line) => line.includes(value)))
      .map(([label, value]) => `${label}　${value}`),
    r.evidence ? `需要核对的材料　${r.evidence}` : '',
    r.counter ? `区别与例外　${r.counter}` : '',
    r.question ? `需要回答　${r.question}` : '',
  ].filter(Boolean).join('\n\n');
}

function cmdMethods(args) {
  const {flags} = parseFlags(args);
  const {rows, receipt} = loadMethods();
  const list = rows.filter((r) => (!flags.kind || r.kind === flags.kind) && (!flags.domain || r.domain === flags.domain));
  if (!list.length) return '本次分类下没有已确认的审查事项。';
  const header = `已确认审查方法 ${list.length} 项（发布 ${receipt.release}）。按完整标题用 method 命令详读。`;
  return [header, ...list.map((r) => `${r.domain} · ${r.title}`)].join('\n');
}

function cmdMethod(args) {
  const title = args.join(' ').trim();
  if (!title) throw new Error('请输入目录中的完整标题。');
  const {rows} = loadMethods();
  const found = rows.find((r) => r.title === title);
  if (!found) throw new Error('该标题未列入当前审查方法目录，请用 methods 查看完整名称。');
  return methodDetail(found);
}

function normalizeText(value) {
  return String(value || '').normalize('NFKC').toLowerCase().replace(/\s/g, '');
}

function cmdCompany(args) {
  const [sub, ...rest] = args;
  const library = readJson('company.json');
  if (sub === 'search') {
    const {flags, rest: words} = parseFlags(rest);
    const query = words.join(' ').trim();
    const section = flags.section || '';
    const offset = Number(flags.offset || 0);
    if (section && !library.cards.some((c) => c.section === section)) {
      throw new Error('请从目录中选取事项范围。');
    }
    if (!Number.isSafeInteger(offset) || offset < 0) throw new Error('请选择有效的目录位置。');
    const q = normalizeText(query);
    const hits = library.cards
      .filter((c) => !section || c.section === section)
      .map((c) => {
        const indexed = [normalizeText(c.title), normalizeText(c.topic), normalizeText((c.groups || []).join(' ')), normalizeText((c.fields || []).map((f) => f[1]).join(' '))];
        const weights = [12, 8, 4, 1];
        let score = c.id === query ? 10000 : 0;
        for (let i = 0; i < indexed.length; i += 1) {
          if (q && indexed[i].includes(q)) score += weights[i] * 2;
        }
        return {c, score};
      })
      .filter((r) => !q || r.score > 0)
      .sort((a, b) => b.score - a.score);
    const items = hits.slice(offset, offset + 12).map(({c}) => c);
    if (!items.length) return '未查到对应事项。可换用合同用语，或按事项类别查看目录。';
    const lines = items.map((c) => `**${c.title}**　${c.status}\n${c.location}`);
    if (offset + items.length < hits.length) {
      lines.push(`还有 ${hits.length - offset - items.length} 项，使用 --offset ${offset + items.length} 继续查看。`);
    }
    return `企业审查参考（${library.edition}，${library.scope}）\n\n${lines.join('\n\n')}`;
  }
  if (sub === 'card') {
    const key = rest.join(' ').trim();
    const unique = library.cards.filter((c) => c.title === key || c.location === key);
    const card = library.cards.find((c) => c.id === key) || (unique.length === 1 ? unique[0] : null);
    if (!card) throw new Error('请使用目录中列明的完整出处或唯一事项名称。');
    const legal = (library.families || []).filter((f) => (card.groups || []).includes(f.name));
    const related = (card.related || []).map((id) => library.cards.find((c) => c.id === id)).filter(Boolean);
    return [
      `**${card.title}**`,
      `${card.location}　${card.status}`,
      ...(card.fields || []).map(([label, value]) => `${label}　${value}`),
      ...legal.map((f) => `本案应追问　${f.question} ${f.evidence} ${f.claim}`),
      related.length ? `另请对照　${related.map((r) => r.title).join('、')}` : '',
      '这些问题供企业合同审查参考。具体审批、豁免或批准权限需由本案适用主体的现行制度原文支持。',
    ].filter(Boolean).join('\n\n');
  }
  throw new Error(usage());
}

function readPacket(file) {
  if (!file) throw new Error('请提供 packet JSON 文件路径。');
  return JSON.parse(fs.readFileSync(file, 'utf8'));
}

function writeOutputs(dir, base, markdown, html) {
  fs.mkdirSync(dir, {recursive: true});
  const mdPath = path.join(dir, `${base}.md`);
  const htmlPath = path.join(dir, `${base}.html`);
  fs.writeFileSync(mdPath, markdown);
  fs.writeFileSync(htmlPath, html);
  return {mdPath, htmlPath};
}

function cmdFields() {
  return [civilOpeningDescription, '', 'packet JSON schema:', JSON.stringify(caseOpeningFields, null, 2)].join('\n');
}

function cmdAnalyze(args) {
  const packet = readPacket(args[0]);
  return JSON.stringify(analyzeCase(packet), null, 2);
}

function cmdCounsel(args) {
  const {flags, rest} = parseFlags(args);
  const packet = readPacket(rest[0]);
  const result = analyzeCase(packet);
  const report = makeCounselReport(result, Number(flags.revision || 1), []);
  if (flags.out) {
    const paths = writeOutputs(flags.out, `${result.id}-counsel`, report.markdown, report.html);
    return `${report.markdown}\n\n已写入:\n- ${paths.mdPath}\n- ${paths.htmlPath}`;
  }
  return report.markdown;
}

function cmdReport(args) {
  const {flags, rest} = parseFlags(args);
  const packet = readPacket(rest[0]);
  const result = analyzeCase(packet);
  const report = makeReport(result, Number(flags.revision || 1), []);
  if (flags.out) {
    const paths = writeOutputs(flags.out, `${result.id}-report`, report.markdown, report.html);
    return `${report.summary}\n\n已写入:\n- ${paths.mdPath}\n- ${paths.htmlPath}`;
  }
  return report.markdown;
}

function cmdWord(args) {
  const [packetFile, reviewFile, outFile] = args;
  if (!packetFile || !reviewFile || !outFile) {
    throw new Error('用法：civil-cli.mjs word <packet.json> <review.json> <out.docx>');
  }
  const packet = readPacket(packetFile);
  const review = JSON.parse(fs.readFileSync(reviewFile, 'utf8'));
  const bytes = generateLegalReport(packet, review);
  fs.mkdirSync(path.dirname(path.resolve(outFile)), {recursive: true});
  fs.writeFileSync(outFile, bytes);
  return `已生成 Word 审查意见：${path.resolve(outFile)}（${bytes.length} 字节）`;
}

function cmdRevise(args) {
  const [sourceFile, packetFile, changesFile, outFile] = args;
  if (!sourceFile || !packetFile || !changesFile || !outFile) {
    throw new Error('用法：civil-cli.mjs revise <source.docx> <packet.json> <changes.json> <out.docx>');
  }
  const bytes = fs.readFileSync(sourceFile);
  const packet = readPacket(packetFile);
  const changes = JSON.parse(fs.readFileSync(changesFile, 'utf8'));
  const out = reviseContract(bytes, changes, packet);
  fs.mkdirSync(path.dirname(path.resolve(outFile)), {recursive: true});
  fs.writeFileSync(outFile, out);
  return `已生成带修订的合同：${path.resolve(outFile)}（${out.length} 字节）`;
}

function main() {
  const [command, ...args] = process.argv.slice(2);
  switch (command) {
    case 'ontology':
      return cmdOntology(args);
    case 'statute':
      return cmdStatute(args);
    case 'methods':
      return cmdMethods(args);
    case 'method':
      return cmdMethod(args);
    case 'company':
      return cmdCompany(args);
    case 'fields':
      return cmdFields();
    case 'analyze':
      return cmdAnalyze(args);
    case 'counsel':
      return cmdCounsel(args);
    case 'report':
      return cmdReport(args);
    case 'word':
      return cmdWord(args);
    case 'revise':
      return cmdRevise(args);
    case '-h':
    case '--help':
    case undefined:
      return usage();
    default:
      throw new Error(`未知命令：${command}\n\n${usage()}`);
  }
}

try {
  process.stdout.write(`${main()}\n`);
} catch (error) {
  process.stderr.write(`错误: ${error.message}\n`);
  process.exit(1);
}
