'use strict';

const header = document.querySelector('.site-header');
const menu = header.querySelector('.menu-toggle');
const nav = header.querySelector('.site-nav');
const mobileLayout = window.matchMedia('(max-width: 49rem)');

if (!['http:', 'https:'].includes(window.location.protocol)) {
  header.querySelector('.admin-entry').href = 'http://127.0.0.1:8000/admin';
}

function setMenu(open) {
  header.classList.toggle('is-open', open);
  menu.setAttribute('aria-expanded', String(open));
  menu.setAttribute('aria-label', open ? 'Закрыть меню' : 'Открыть меню');
}

function menuIsOpen() {
  return menu.getAttribute('aria-expanded') === 'true';
}

header.classList.add('menu-ready');
menu.hidden = false;
menu.addEventListener('click', () => setMenu(!menuIsOpen()));
nav.addEventListener('click', (event) => {
  if (menuIsOpen() && event.target.closest('a')) setMenu(false);
});
mobileLayout.addEventListener('change', () => setMenu(false));

document.addEventListener('pointerdown', (event) => {
  if (menuIsOpen() && !header.contains(event.target)) setMenu(false);
});
document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape' && menuIsOpen()) {
    setMenu(false);
    menu.focus();
  }
});

const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
const visual = document.querySelector('[data-motion]');
const motionToggle = visual.querySelector('.motion-toggle');

function updateMotionPreference({ matches: reduceMotion }) {
  visual.classList.toggle('motion-ready', !reduceMotion);
  motionToggle.hidden = reduceMotion;
}

updateMotionPreference(prefersReducedMotion);
prefersReducedMotion.addEventListener('change', updateMotionPreference);
motionToggle.addEventListener('click', () => {
  const paused = visual.classList.toggle('is-paused');
  motionToggle.setAttribute('aria-pressed', String(paused));
  motionToggle.title = paused ? 'Возобновить анимацию' : 'Пауза анимации';
});

if ('IntersectionObserver' in window) {
  const visualObserver = new IntersectionObserver(([entry]) => {
    visual.classList.toggle('is-offscreen', !entry.isIntersecting);
  });
  visualObserver.observe(visual);

  const revealTargets = document.querySelectorAll('[data-reveal]');
  let previousScrollY = window.scrollY;
  let scrollingDown = true;

  window.addEventListener('scroll', () => {
    const currentScrollY = window.scrollY;
    if (currentScrollY !== previousScrollY) scrollingDown = currentScrollY > previousScrollY;
    previousScrollY = currentScrollY;
  }, { passive: true });

  const revealObserver = new IntersectionObserver((entries) => {
    for (const { target, isIntersecting, boundingClientRect, rootBounds } of entries) {
      if (!isIntersecting) {
        const viewportBottom = rootBounds?.bottom ?? window.innerHeight;
        target.classList.remove('did-reveal');
        target.classList.toggle('will-reveal', boundingClientRect.top >= viewportBottom);
        continue;
      }

      target.classList.remove('will-reveal');
      if (scrollingDown) target.classList.add('did-reveal');
    }
  });

  function updateRevealObservation({ matches: reduceMotion }) {
    if (reduceMotion) {
      revealObserver.disconnect();
      revealObserver.takeRecords();
      revealTargets.forEach((element) => element.classList.remove('will-reveal', 'did-reveal'));
      return;
    }

    revealTargets.forEach((element) => revealObserver.observe(element));
  }

  updateRevealObservation(prefersReducedMotion);
  prefersReducedMotion.addEventListener('change', updateRevealObservation);
}

const dialog = document.querySelector('.case-dialog');

if (typeof dialog.showModal === 'function') {
  const caseTitle = dialog.querySelector('#case-title');
  const caseDisplay = dialog.querySelector('.case-display');
  const caseImage = dialog.querySelector('.case-preview');
  const caseAbout = dialog.querySelector('.case-about');
  const caseDescription = dialog.querySelector('.case-description');
  const caseViews = dialog.querySelector('.case-views');
  const caseCaption = dialog.querySelector('.case-caption-title');
  const caseCount = dialog.querySelector('.case-count');
  const casePrevious = dialog.querySelector('.case-previous');
  const caseNext = dialog.querySelector('.case-next');

  caseAbout.addEventListener('click', () => {
    const expanded = caseAbout.getAttribute('aria-expanded') === 'true';
    caseAbout.setAttribute('aria-expanded', String(!expanded));
  });

  casePrevious.addEventListener('click', () => {
    caseViews.querySelector('[aria-pressed="true"]')?.previousElementSibling?.click();
  });

  caseNext.addEventListener('click', () => {
    caseViews.querySelector('[aria-pressed="true"]')?.nextElementSibling?.click();
  });

  document.querySelectorAll('a.project-folder').forEach((link) => {
    const album = document.getElementById(link.hash.slice(1));
    const folder = document.createElement('button');
    folder.type = 'button';
    folder.className = link.className;
    folder.setAttribute('aria-labelledby', link.getAttribute('aria-labelledby'));
    folder.setAttribute('aria-describedby', link.getAttribute('aria-describedby'));
    folder.setAttribute('aria-haspopup', 'dialog');
    folder.setAttribute('aria-controls', dialog.id);
    folder.append(...link.childNodes);
    link.replaceWith(folder);

    folder.addEventListener('click', () => {
      caseTitle.textContent = folder.querySelector('.folder-title').textContent;
      caseDescription.textContent = album.querySelector('.album-summary').textContent;
      caseAbout.setAttribute('aria-expanded', 'false');

      const shots = [...album.querySelectorAll('figure')].map((figure) => {
        const image = figure.querySelector('img');
        const width = Number(image.getAttribute('width'));
        const height = Number(image.getAttribute('height'));
        return { image, width, height, label: figure.querySelector('figcaption').textContent };
      });

      const buttons = shots.map(({ image, width, height, label }, index) => {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'case-view';
        button.toggleAttribute('data-portrait', height > width);

        const thumbnail = image.cloneNode(false);
        thumbnail.alt = '';
        const text = document.createElement('span');
        text.textContent = label;
        button.append(thumbnail, text);
        button.addEventListener('click', () => selectShot(index));
        return button;
      });

      function selectShot(index) {
        const { image, width, height, label } = shots[index];
        caseDisplay.toggleAttribute('data-portrait', height > width);
        caseImage.width = width;
        caseImage.height = height;
        caseImage.alt = image.alt;
        caseImage.src = image.src;
        caseCaption.textContent = label;
        caseCount.textContent = `${index + 1} / ${shots.length}`;
        casePrevious.setAttribute('aria-disabled', String(index === 0));
        caseNext.setAttribute('aria-disabled', String(index === shots.length - 1));
        buttons.forEach((button, position) => button.setAttribute('aria-pressed', String(position === index)));

        const selected = buttons[index];
        const right = selected.offsetLeft + selected.offsetWidth + 2 - caseViews.clientWidth;
        const bottom = selected.offsetTop + selected.offsetHeight + 2 - caseViews.clientHeight;
        caseViews.scrollTo({
          left: Math.min(selected.offsetLeft - 2, Math.max(caseViews.scrollLeft, right)),
          top: Math.min(selected.offsetTop - 2, Math.max(caseViews.scrollTop, bottom)),
        });
      }

      caseViews.replaceChildren(...buttons);
      folder.focus({ preventScroll: true });
      dialog.showModal();
      selectShot(0);
      dialog.scrollTop = 0;
    });
  });

  dialog.addEventListener('click', (event) => {
    if (event.target !== dialog) return;

    const { left, right, top, bottom } = dialog.getBoundingClientRect();
    if (event.clientX < left || event.clientX > right || event.clientY < top || event.clientY > bottom) {
      dialog.close();
    }
  });
}
