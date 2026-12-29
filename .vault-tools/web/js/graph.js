/**
 * Deterministic radial neighbor-graph SVG renderer for AI Notes.
 * Respects semantic Apple CSS variables, supports keyboard + click selection,
 * and dynamically scales hit circles so mobile touch targets stay >= 44 CSS px.
 */

export function renderNeighborGraph(container, graphData, onSelectNode) {
  if (container._graphResizeObserver) {
    container._graphResizeObserver.disconnect();
    container._graphResizeObserver = null;
  }

  container.innerHTML = '';
  const nodes = graphData?.nodes || [];
  const edges = graphData?.edges || [];

  if (!nodes.length) {
    container.innerHTML = `
      <div class="empty-state">
        <p class="t-headline">No Linked Notes Yet</p>
        <p class="t-subhead t-secondary">Connect notes using [[wikilinks]] to see their neighborhood here.</p>
      </div>
    `;
    return;
  }

  const width = 760;
  const height = 420;
  const cx = width / 2;
  const cy = height / 2;

  const computeHitRadius = () => {
    const renderedWidth = container.clientWidth || width;
    const scale = width / Math.max(renderedWidth, 240);
    // Guarantee >= 44 CSS px diameter (22 CSS px radius) at every viewport width
    return Math.max(22, Math.ceil(22 * scale));
  };

  // Deterministic concentric rings by hop distance (0 = center, 1 = direct, 2+ = outer)
  const rings = new Map();
  for (const node of nodes) {
    const d = node.is_center ? 0 : Math.max(1, node.distance || 1);
    if (!rings.has(d)) rings.set(d, []);
    rings.get(d).push(node);
  }

  const coords = new Map();
  for (const [dist, group] of rings.entries()) {
    if (dist === 0) {
      coords.set(group[0].id, { x: cx, y: cy });
      continue;
    }
    const rx = Math.min(width * 0.4, dist === 1 ? 155 : dist === 2 ? 265 : 330);
    const ry = Math.min(height * 0.4, dist === 1 ? 120 : dist === 2 ? 175 : 190);
    const offset = dist % 2 === 0 ? Math.PI / Math.max(group.length, 2) : -Math.PI / 2;
    group.forEach((node, idx) => {
      const angle = offset + (2 * Math.PI * idx) / group.length;
      coords.set(node.id, {
        x: cx + rx * Math.cos(angle),
        y: cy + ry * Math.sin(angle),
      });
    });
  }

  const svgNS = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(svgNS, 'svg');
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
  svg.setAttribute('class', 'graph-svg');
  svg.setAttribute('role', 'img');
  svg.setAttribute('aria-label', `Neighbor graph with ${nodes.length} notes and ${edges.length} links`);

  // Edges layer
  const edgeGroup = document.createElementNS(svgNS, 'g');
  for (const edge of edges) {
    const a = coords.get(edge.from);
    const b = coords.get(edge.to);
    if (!a || !b) continue;
    const line = document.createElementNS(svgNS, 'line');
    line.setAttribute('x1', a.x.toFixed(1));
    line.setAttribute('y1', a.y.toFixed(1));
    line.setAttribute('x2', b.x.toFixed(1));
    line.setAttribute('y2', b.y.toFixed(1));
    line.setAttribute('class', 'graph-edge');
    edgeGroup.appendChild(line);
  }
  svg.appendChild(edgeGroup);

  // Nodes layer
  const nodeGroup = document.createElementNS(svgNS, 'g');
  const hitCircles = [];
  const initialHitR = computeHitRadius();

  for (const node of nodes) {
    const pos = coords.get(node.id);
    if (!pos) continue;
    const g = document.createElementNS(svgNS, 'g');
    const distClass = node.is_center ? 'graph-node--center' : node.distance >= 2 ? 'graph-node--far' : '';
    g.setAttribute('class', `graph-node ${distClass}`.trim());
    g.setAttribute('tabindex', '0');
    g.setAttribute('role', 'button');
    g.setAttribute('aria-label', `${node.title} (${node.degree} links)`);

    // Invisible dynamically-scaled >= 44 CSS px hit target
    const hit = document.createElementNS(svgNS, 'circle');
    hit.setAttribute('cx', pos.x.toFixed(1));
    hit.setAttribute('cy', pos.y.toFixed(1));
    hit.setAttribute('r', String(initialHitR));
    hit.setAttribute('fill', 'transparent');
    hit.setAttribute('class', 'graph-node-hit');
    g.appendChild(hit);
    hitCircles.push(hit);

    const radius = node.is_center ? 13 : Math.min(11, 7 + Math.min(node.degree, 4));
    const focusRing = document.createElementNS(svgNS, 'circle');
    focusRing.setAttribute('cx', pos.x.toFixed(1));
    focusRing.setAttribute('cy', pos.y.toFixed(1));
    focusRing.setAttribute('r', String(radius + 5));
    focusRing.setAttribute('class', 'graph-node-focus-ring');
    g.appendChild(focusRing);

    const circle = document.createElementNS(svgNS, 'circle');
    circle.setAttribute('cx', pos.x.toFixed(1));
    circle.setAttribute('cy', pos.y.toFixed(1));
    circle.setAttribute('r', String(radius));
    circle.setAttribute('class', 'graph-node-circle');
    g.appendChild(circle);

    const label = document.createElementNS(svgNS, 'text');
    label.setAttribute('x', pos.x.toFixed(1));
    label.setAttribute('y', (pos.y + radius + 16).toFixed(1));
    label.setAttribute('class', 'graph-node-label');
    const shortTitle = node.title.length > 22 ? `${node.title.slice(0, 21)}…` : node.title;
    label.textContent = shortTitle;
    g.appendChild(label);

    const activate = () => {
      nodeGroup.querySelectorAll('.graph-node--selected').forEach((el) => {
        el.classList.remove('graph-node--selected');
      });
      g.classList.add('graph-node--selected');
      onSelectNode(node);
    };
    g.addEventListener('click', activate);
    g.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        activate();
      }
    });
    nodeGroup.appendChild(g);
  }
  svg.appendChild(nodeGroup);
  container.appendChild(svg);

  if (typeof ResizeObserver !== 'undefined') {
    const observer = new ResizeObserver(() => {
      const nextR = String(computeHitRadius());
      for (const hit of hitCircles) {
        hit.setAttribute('r', nextR);
      }
    });
    observer.observe(container);
    container._graphResizeObserver = observer;
  }
}
