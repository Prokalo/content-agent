// Runs inside the source page. Finds the quote (and an optional short phrase to circle),
// draws a highlighter stroke over the quote and a hand-drawn ellipse around the phrase,
// and returns the page-coordinate boxes to screenshot. Pure DOM: no network, no clicks.
(args) => {
  const { quote, circle, highlight, ink, topHeight } = args;
  const norm = (s) => s.replace(/[\u2018\u2019\u02BC]/g, "'").replace(/[\u201C\u201D]/g, '"')
    .replace(/[\u00A0\u2007\u202F]/g, ' ').replace(/[\u2013\u2014]/g, '-');

  // Hide cookie banners, consent dialogs and anything pinned over the page.
  const style = document.createElement('style');
  style.textContent = '[class*="cookie" i],[id*="cookie" i],[class*="consent" i],[id*="consent" i],' +
    '[aria-modal="true"],dialog[open]{display:none!important}';
  document.head.appendChild(style);
  for (const el of document.body.querySelectorAll('*')) {
    const pos = getComputedStyle(el).position;
    if (pos === 'fixed') el.style.setProperty('visibility', 'hidden', 'important');
    if (pos === 'sticky') el.style.setProperty('position', 'static', 'important');
  }

  // One string of the page's visible text, whitespace collapsed, with a map back to text nodes.
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, {
    acceptNode: (n) => {
      const p = n.parentElement;
      if (!p || ['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE'].includes(p.tagName)) return NodeFilter.FILTER_REJECT;
      return NodeFilter.FILTER_ACCEPT;
    },
  });
  let text = '';
  const map = [];
  let prevSpace = true;
  while (walker.nextNode()) {
    const n = walker.currentNode;
    const t = norm(n.nodeValue);
    for (let i = 0; i < t.length; i++) {
      if (/\s/.test(t[i])) {
        if (prevSpace) continue;
        text += ' '; map.push([n, i]); prevSpace = true;
      } else {
        text += t[i]; map.push([n, i]); prevSpace = false;
      }
    }
  }
  const find = (q, from) => {
    q = norm(q).replace(/\s+/g, ' ').trim();
    if (!q) return null;
    let i = text.indexOf(q, from || 0);
    if (i < 0) i = text.toLowerCase().indexOf(q.toLowerCase(), from || 0);
    if (i < 0) return null;
    const r = document.createRange();
    const [sn, so] = map[i];
    const [en, eo] = map[i + q.length - 1];
    r.setStart(sn, so);
    r.setEnd(en, eo + 1);
    return { range: r, index: i };
  };

  const q = find(quote);
  if (!q) return { error: 'quote not found on the page' };
  const sx = window.scrollX, sy = window.scrollY;
  const layer = document.createElement('div');
  // No z-index on the layer: a stacking context would keep the multiply blend from reaching the text.
  layer.style.cssText = 'position:absolute;left:0;top:0;width:0;height:0;pointer-events:none;mix-blend-mode:multiply';
  document.body.appendChild(layer);

  // Highlighter: one slightly uneven stroke per line of the quote.
  const lines = [];
  for (const rc of q.range.getClientRects()) {
    if (rc.width < 2) continue;
    const last = lines[lines.length - 1];
    if (last && Math.abs(last.top - rc.top) < rc.height / 2) {
      last.left = Math.min(last.left, rc.left); last.right = Math.max(last.right, rc.right);
      last.bottom = Math.max(last.bottom, rc.bottom);
    } else lines.push({ left: rc.left, right: rc.right, top: rc.top, bottom: rc.bottom });
  }
  lines.forEach((l, k) => {
    const h = document.createElement('div');
    const pad = (l.bottom - l.top) * 0.12;
    h.style.cssText = `position:absolute;left:${l.left + sx - 3}px;top:${l.top + sy + pad}px;` +
      `width:${l.right - l.left + 6}px;height:${l.bottom - l.top - pad * 1.4}px;background:${highlight};` +
      `border-radius:3px 6px 4px 7px;transform:rotate(${k % 2 ? 0.25 : -0.3}deg)`;
    layer.appendChild(h);
  });

  // Hand-drawn ellipse around the phrase, if it is on the page near the quote.
  let circleBox = null;
  if (circle) {
    const c = find(circle, Math.max(0, q.index - 400));
    if (c) {
      const rs = [...c.range.getClientRects()].filter((r) => r.width > 1);
      if (rs.length) {
        const b = { left: Math.min(...rs.map((r) => r.left)), right: Math.max(...rs.map((r) => r.right)),
          top: Math.min(...rs.map((r) => r.top)), bottom: Math.max(...rs.map((r) => r.bottom)) };
        const padX = 9, padY = 6;
        const w = b.right - b.left + padX * 2, hgt = b.bottom - b.top + padY * 2;
        const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
        svg.setAttribute('width', w + 12); svg.setAttribute('height', hgt + 12);
        svg.style.cssText = `position:absolute;left:${b.left + sx - padX - 6}px;top:${b.top + sy - padY - 6}px;overflow:visible`;
        const cx = w / 2 + 6, cy = hgt / 2 + 6, rx = w / 2, ry = hgt / 2;
        let d = '';
        for (let k = 0; k <= 64; k++) {
          const a = -0.6 + (k / 64) * Math.PI * 2.12;
          const wob = 1 + 0.035 * Math.sin(a * 3) + 0.03 * (k / 64);
          const x = cx + rx * wob * Math.cos(a), y = cy + ry * wob * Math.sin(a);
          d += (k ? 'L' : 'M') + x.toFixed(1) + ' ' + y.toFixed(1);
        }
        const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
        path.setAttribute('d', d); path.setAttribute('fill', 'none'); path.setAttribute('stroke', ink);
        path.setAttribute('stroke-width', '3'); path.setAttribute('stroke-linecap', 'round');
        path.setAttribute('stroke-linejoin', 'round');
        svg.appendChild(path); layer.appendChild(svg);
        circleBox = { left: b.left + sx - padX - 8, top: b.top + sy - padY - 8,
          right: b.right + sx + padX + 8, bottom: b.bottom + sy + padY + 8 };
      }
    }
  }

  // What to screenshot: the quote's block (paragraph or list item), plus the circle.
  let node = q.range.commonAncestorContainer;
  if (node.nodeType === 3) node = node.parentElement;
  const block = node.closest('p,li,blockquote,dd,figcaption,h2,h3,h4') || node;
  const br = block.getBoundingClientRect();
  let qb = { left: br.left + sx, top: br.top + sy, right: br.right + sx, bottom: br.bottom + sy };
  if (circleBox) qb = { left: Math.min(qb.left, circleBox.left), top: Math.min(qb.top, circleBox.top),
    right: Math.max(qb.right, circleBox.right), bottom: Math.max(qb.bottom, circleBox.bottom) };
  const pad = 18;
  const quoteClip = { x: Math.max(0, qb.left - pad), y: Math.max(0, qb.top - pad),
    width: qb.right - qb.left + pad * 2, height: qb.bottom - qb.top + pad * 2 };

  // The top of the article: its headline and whatever sits under it (often the hero image).
  const h1 = document.querySelector('main h1, article h1, h1');
  let topClip = null;
  if (h1) {
    const hr = h1.getBoundingClientRect();
    topClip = { x: 0, y: Math.max(0, hr.top + sy - 48), width: document.documentElement.clientWidth, height: topHeight };
  }
  return { quoteClip, topClip, title: h1 ? h1.innerText.trim() : document.title, lines: lines.length,
    circled: !!circleBox };
}
