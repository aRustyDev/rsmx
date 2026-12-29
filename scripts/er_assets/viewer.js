(() => {
  const viewport = document.querySelector('#schema-map');
  const map = viewport.querySelector('svg');
  const controls = document.querySelector('#map-controls');
  const status = document.querySelector('#map-scale');
  const buttons = new Map([...controls.querySelectorAll('button')].map(button => [button.dataset.action, button]));
  const viewBox = map.viewBox.baseVal;
  const diagram = { width: viewBox.width, height: viewBox.height };
  const entities = new Map([...map.querySelectorAll('[data-entity]')].map(link => [link.dataset.entity, link]));
  const fitPadding = 16;
  const maxScale = 4;
  const zoomStep = 1.3;
  const panStep = 90;
  const epsilon = 0.001;
  let size = {width: 0, height: 0};
  let fitScale = 1;
  let scale = 1;
  let x = 0;
  let y = 0;
  let fitting = true;
  let pinch = null;
  let suppressPointerClickUntil = 0;
  const pointers = new Map();

  const point = (clientX, clientY) => {
    const box = viewport.getBoundingClientRect();
    return {x: clientX - box.left - viewport.clientLeft, y: clientY - box.top - viewport.clientTop};
  };

  const center = () => ({x: size.width / 2, y: size.height / 2});
  const clamp = (value, min, max) => Math.max(min, Math.min(value, max));

  function constrainAxis(offset, frameLength, mapLength) {
    if (mapLength <= frameLength) return (frameLength - mapLength) / 2;
    return clamp(offset, frameLength - mapLength - fitPadding, fitPadding);
  }

  function render() {
    x = constrainAxis(x, size.width, diagram.width * scale);
    y = constrainAxis(y, size.height, diagram.height * scale);
    map.style.transform = 'translate(' + x + 'px, ' + y + 'px) scale(' + scale + ')';
    const value = Math.round(scale * 100) + '%';
    if (status.textContent !== value) status.textContent = value;
    buttons.get('zoom-out').disabled = scale <= fitScale + epsilon;
    buttons.get('zoom-in').disabled = scale >= maxScale - epsilon;
  }

  function fit() {
    fitting = true;
    scale = fitScale;
    x = (size.width - diagram.width * scale) / 2;
    y = (size.height - diagram.height * scale) / 2;
    render();
  }

  function zoomTo(nextScale, from = center(), to = from) {
    const next = clamp(nextScale, fitScale, maxScale);
    if (next <= fitScale + epsilon) {
      fit();
      return;
    }
    fitting = false;
    const ratio = next / scale;
    x = to.x - (from.x - x) * ratio;
    y = to.y - (from.y - y) * ratio;
    scale = next;
    render();
  }

  function panBy(dx, dy) {
    x += dx;
    y += dy;
    render();
  }

  function measure() {
    const width = viewport.clientWidth;
    const height = viewport.clientHeight;
    if (!width || !height || (width === size.width && height === size.height)) return;
    const oldCenter = center();
    size = {width, height};
    fitScale = Math.min((width - 2 * fitPadding) / diagram.width, (height - 2 * fitPadding) / diagram.height);
    if (fitting || scale <= fitScale) fit();
    else zoomTo(scale, oldCenter, center());
  }

  const actions = {
    fit,
    'zoom-out': () => zoomTo(scale / zoomStep),
    'zoom-in': () => zoomTo(scale * zoomStep),
    left: () => panBy(panStep, 0),
    right: () => panBy(-panStep, 0),
    up: () => panBy(0, panStep),
    down: () => panBy(0, -panStep),
  };
  controls.addEventListener('click', event => {
    const button = event.target.closest('button[data-action]');
    if (button) actions[button.dataset.action]();
  });

  viewport.addEventListener('keydown', event => {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    const shortcut = {
      ArrowLeft: 'left', ArrowRight: 'right', ArrowUp: 'up', ArrowDown: 'down',
      '+': 'zoom-in', '=': 'zoom-in', '-': 'zoom-out', Home: 'fit', '0': 'fit',
    }[event.key];
    if (!shortcut) return;
    event.preventDefault();
    actions[shortcut]();
  });

  viewport.addEventListener('wheel', event => {
    if (!event.ctrlKey && !event.metaKey) return;
    event.preventDefault();
    const multiplier = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? size.height : 1;
    const amount = clamp(event.deltaY * multiplier, -200, 200);
    zoomTo(scale * Math.exp(-amount * 0.006), point(event.clientX, event.clientY));
  }, {passive: false});

  function capture(id) {
    if (!viewport.hasPointerCapture(id)) viewport.setPointerCapture(id);
  }

  function pinchFrame() {
    const [a, b] = [...pointers.values()].slice(0, 2);
    return {
      distance: Math.hypot(b.x - a.x, b.y - a.y),
      center: {x: (a.x + b.x) / 2, y: (a.y + b.y) / 2},
    };
  }

  viewport.addEventListener('dragstart', event => event.preventDefault());

  viewport.addEventListener('pointerdown', event => {
    if (event.button !== 0 || pointers.size === 2) return;
    if (!pointers.size) suppressPointerClickUntil = 0;
    const location = point(event.clientX, event.clientY);
    pointers.set(event.pointerId, {...location, origin: location, dragged: false});
    if (pointers.size === 2) {
      pinch = pinchFrame();
      for (const [id, pointer] of pointers) {
        pointer.dragged = true;
        capture(id);
      }
      viewport.classList.add('is-panning');
    }
  });

  viewport.addEventListener('pointermove', event => {
    const pointer = pointers.get(event.pointerId);
    if (!pointer) return;
    const location = point(event.clientX, event.clientY);
    if (pinch) {
      Object.assign(pointer, location);
      const next = pinchFrame();
      if (pinch.distance > 0 && next.distance > 0) {
        zoomTo(scale * next.distance / pinch.distance, pinch.center, next.center);
      }
      pinch = next;
      return;
    }

    if (!pointer.dragged && Math.hypot(location.x - pointer.origin.x, location.y - pointer.origin.y) < 6) return;
    if (!pointer.dragged) {
      pointer.dragged = true;
      capture(event.pointerId);
      viewport.classList.add('is-panning');
    }
    panBy(location.x - pointer.x, location.y - pointer.y);
    Object.assign(pointer, location);
  });

  function finishPointer(event) {
    const pointer = pointers.get(event.pointerId);
    if (!pointer) return;
    if (pointer.dragged) suppressPointerClickUntil = performance.now() + 350;
    pointers.delete(event.pointerId);
    pinch = null;
    if (!pointers.size) viewport.classList.remove('is-panning');
  }

  viewport.addEventListener('pointerup', finishPointer);
  viewport.addEventListener('pointercancel', finishPointer);
  viewport.addEventListener('lostpointercapture', finishPointer);
  viewport.addEventListener('pointerleave', event => {
    if (!viewport.hasPointerCapture(event.pointerId)) finishPointer(event);
  });
  viewport.addEventListener('click', event => {
    if (event.detail && performance.now() < suppressPointerClickUntil) {
      event.preventDefault();
      event.stopPropagation();
    }
  }, true);

  function reveal(link) {
    const box = link.getBBox();
    x = size.width / 2 - (box.x + box.width / 2) * scale;
    y = size.height / 2 - (box.y + box.height / 2) * scale;
    render();
  }

  viewport.addEventListener('focusin', event => {
    const link = event.target.closest('[data-entity]');
    if (!link || fitting) return;
    const bounds = viewport.getBoundingClientRect();
    const box = link.getBoundingClientRect();
    if (box.left < bounds.left || box.right > bounds.right || box.top < bounds.top || box.bottom > bounds.bottom) {
      reveal(link);
    }
  });

  function followFragment() {
    const hash = location.hash.slice(1);
    if (hash.startsWith('keys-') || hash.startsWith('fk-')) {
      const name = hash.startsWith('keys-') ? hash.slice(5) : hash.slice(3).split('--', 1)[0];
      const link = entities.get(name);
      if (link) {
        location.replace(link.getAttribute('href').split('#', 1)[0] + '#' + hash);
        return;
      }
    }

    const link = hash.startsWith('table-') && entities.get(hash.slice(6));
    if (link) {
      zoomTo(Math.max(scale, 1.15));
      reveal(link);
      viewport.scrollIntoView({block: 'nearest'});
      link.focus({preventScroll: true});
    }
  }

  window.addEventListener('hashchange', followFragment);
  controls.hidden = false;
  viewport.classList.add('map-ready');
  measure();
  new ResizeObserver(measure).observe(viewport);
  followFragment();
})();
