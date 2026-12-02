import React from 'react';
import katex from 'katex';
import 'katex/dist/katex.min.css';

function CodeBlock({ code }) {
  const [copied, setCopied] = React.useState(false);
  const copy = async () => {
    await navigator.clipboard.writeText(code);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1500);
  };
  return <div className="advisor-code-block"><button type="button" className="advisor-copy-icon" onClick={copy} title={copied ? 'Скопировано' : 'Копировать код'} aria-label={copied ? 'Код скопирован' : 'Копировать код'}>{copied ? '✓' : <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/></svg>}</button><pre><code>{code}</code></pre></div>;
}

function renderInline(text, keyPrefix) {
  const pattern = /(\\\([^\n]+?\\\)|\$[^$\n]+\$|`[^`]+`|\*\*[^*]+\*\*|__[^_]+__|\*[^*\n]+\*|_[^_\n]+_|\[[^\]]+\]\(https?:\/\/[^\s)]+\))/g;
  const nodes = [];
  let cursor = 0;
  let index = 0;
  for (const match of text.matchAll(pattern)) {
    const token = match[0];
    const start = match.index;
    if (start > cursor) nodes.push(text.slice(cursor, start));
    let node = token;
    if (token.startsWith('$') || token.startsWith('\\(')) {
      const formula = token.startsWith('$') ? token.slice(1, -1) : token.slice(2, -2);
      try {
        node = <span key={`${keyPrefix}-${index}`} dangerouslySetInnerHTML={{ __html: katex.renderToString(formula, { throwOnError: false, trust: false }) }} />;
      } catch {
        node = <code key={`${keyPrefix}-${index}`}>{formula}</code>;
      }
    }
    else if (token.startsWith('`')) node = <code key={`${keyPrefix}-${index}`}>{token.slice(1, -1)}</code>;
    else if (token.startsWith('**') || token.startsWith('__')) node = <strong key={`${keyPrefix}-${index}`}>{token.slice(2, -2)}</strong>;
    else if (token.startsWith('*') || token.startsWith('_')) node = <em key={`${keyPrefix}-${index}`}>{token.slice(1, -1)}</em>;
    else {
      const link = token.match(/^\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)$/);
      if (link) node = <a key={`${keyPrefix}-${index}`} href={link[2]} target="_blank" rel="noreferrer">{link[1]}</a>;
    }
    nodes.push(node);
    cursor = start + token.length;
    index += 1;
  }
  if (cursor < text.length) nodes.push(text.slice(cursor));
  return nodes;
}

export default function MarkdownMessage({ content }) {
  const lines = String(content || '').replace(/\r/g, '').split('\n');
  const blocks = [];
  let paragraph = [];
  let list = [];
  let listType = '';
  let code = [];
  let inCode = false;
  const flushParagraph = () => {
    if (paragraph.length) blocks.push(<p key={`p-${blocks.length}`}>{renderInline(paragraph.join(' '), `p-${blocks.length}`)}</p>);
    paragraph = [];
  };
  const flushList = () => {
    if (!list.length) return;
    const Tag = listType === 'ol' ? 'ol' : 'ul';
    blocks.push(<Tag key={`list-${blocks.length}`}>{list.map((item, index) => <li key={index}>{renderInline(item, `li-${blocks.length}-${index}`)}</li>)}</Tag>);
    list = [];
    listType = '';
  };
  lines.forEach((line) => {
    if (line.trim().startsWith('```')) {
      flushParagraph(); flushList();
      if (inCode) blocks.push(<CodeBlock key={`code-${blocks.length}`} code={code.join('\n')} />);
      code = []; inCode = !inCode; return;
    }
    if (inCode) { code.push(line); return; }
    if (!line.trim()) { flushParagraph(); flushList(); return; }
    const heading = line.match(/^\s{0,3}(#{1,6})\s+(.+)$/);
    if (heading) {
      flushParagraph(); flushList();
      const Tag = `h${heading[1].length}`;
      blocks.push(<Tag key={`h-${blocks.length}`}>{renderInline(heading[2], `h-${blocks.length}`)}</Tag>);
      return;
    }
    if (/^\s*([-*_]\s*){3,}$/.test(line)) { flushParagraph(); flushList(); blocks.push(<hr key={`hr-${blocks.length}`} />); return; }
    const item = line.match(/^\s*(?:[-*+]\s+|\d+[.)]\s+)(.+)$/);
    if (item) {
      flushParagraph();
      const type = /^\s*\d/.test(line) ? 'ol' : 'ul';
      if (listType && listType !== type) flushList();
      listType = type; list.push(item[1]); return;
    }
    flushList(); paragraph.push(line.trim());
  });
  flushParagraph(); flushList();
  if (inCode) blocks.push(<CodeBlock key={`code-${blocks.length}`} code={code.join('\n')} />);
  return <div className="advisor-markdown">{blocks}</div>;
}
