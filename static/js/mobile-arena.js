// =========================================================================
// 8-BIT SMASH ARENA — MOBILE FIGHTER CREATOR, LOBBY & TOUCH GAMEPAD
// =========================================================================
(function () {
  const SKIN_SWATCHES = ['#ffdfc4', '#f0c8a0', '#d9a066', '#a86b3c', '#6f4224', '#84cc16', '#38bdf8'];
  const HAIR_SWATCHES = ['#1f2937', '#78350f', '#facc15', '#ef4444', '#ff2a85', '#00f5d4', '#a855f7', '#f8fafc'];
  const PRIMARY_SWATCHES = ['#ff2a85', '#00f5d4', '#3b82f6', '#ef4444', '#22c55e', '#f97316', '#a855f7', '#eab308'];
  const ACCENT_SWATCHES = ['#facc15', '#ffffff', '#00f5d4', '#ff2a85', '#38bdf8', '#fb7185', '#4ade80', '#c084fc'];

  let myFighter = null;
  let arenaState = null;
  let creatorOpen = false;
  let previewTick = 0;
  let photoPreviewImg = null;
  let photoPreviewSrc = '';

  const padState = {
    left: false,
    right: false,
    up: false,
    down: false,
    jump: false,
    attack: false,
    special: false,
    shield: false,
  };
  let activePointers = {}; // pointerId -> btnName
  let lastSentJson = '';

  function sendPadState(force = false) {
    const json = JSON.stringify(padState);
    if (!force && json === lastSentJson) return;
    lastSentJson = json;
    if (typeof window.sendMobileWsMessage === 'function') {
      window.sendMobileWsMessage({ type: 'fighter_input', input: { ...padState } });
    }
  }

  function recomputePadFromPointers() {
    const next = { left: false, right: false, up: false, down: false, jump: false, attack: false, special: false, shield: false };
    Object.values(activePointers).forEach(btn => {
      if (btn && btn in next) next[btn] = true;
    });
    Object.assign(padState, next);
    sendPadState();
  }

  function bindTouchGamepad() {
    const btns = document.querySelectorAll('[data-pad-btn]');
    btns.forEach(btnEl => {
      const name = btnEl.getAttribute('data-pad-btn');

      btnEl.addEventListener('pointerdown', (e) => {
        e.preventDefault();
        try { btnEl.setPointerCapture(e.pointerId); } catch (err) {}
        activePointers[e.pointerId] = name;
        btnEl.style.filter = 'brightness(1.35)';
        btnEl.style.transform = 'translate(2px, 2px)';
        recomputePadFromPointers();
      }, { passive: false });

      // Allow sliding thumb smoothly between Left and Right D-Pad buttons
      if (name === 'left' || name === 'right') {
        btnEl.addEventListener('pointermove', (e) => {
          if (!(e.pointerId in activePointers)) return;
          const elUnder = document.elementFromPoint(e.clientX, e.clientY);
          const padBtn = elUnder && elUnder.closest ? elUnder.closest('[data-pad-btn]') : null;
          const underName = padBtn ? padBtn.getAttribute('data-pad-btn') : null;
          if (underName === 'left' || underName === 'right') {
            if (activePointers[e.pointerId] !== underName) {
              activePointers[e.pointerId] = underName;
              recomputePadFromPointers();
            }
          }
        }, { passive: false });
      }

      const release = (e) => {
        if (e.pointerId in activePointers) {
          delete activePointers[e.pointerId];
          btnEl.style.filter = '';
          btnEl.style.transform = '';
          recomputePadFromPointers();
        }
      };
      btnEl.addEventListener('pointerup', release);
      btnEl.addEventListener('pointercancel', release);
      btnEl.addEventListener('lostpointercapture', release);
    });
  }

  // ---- Mini 8-Bit Fighter Renderer (for Lobby & Creator Preview Canvases) ----
  function drawMiniFighter(canvasId, fighter, tick) {
    const c = document.getElementById(canvasId);
    if (!c || !fighter) return;
    const g = c.getContext('2d');
    const w = c.width;
    const h = c.height;
    g.clearRect(0, 0, w, h);
    g.fillStyle = '#090518';
    g.fillRect(0, 0, w, h);

    // Subtle pixel floor
    g.fillStyle = '#1d1138';
    g.fillRect(0, h - 10, w, 10);
    g.fillStyle = '#00f5d4';
    g.fillRect(0, h - 10, w, 2);

    const cfg = fighter.config || {};
    const scale = w / 48;
    const cx = Math.floor(w / 2);
    const cy = Math.floor(h * 0.58);
    const bob = Math.abs(Math.sin(tick * 0.14)) * 2 * scale;
    const stride = Math.round(Math.sin(tick * 0.2) * 2.5 * scale);

    const bodyColor = cfg.primary_color || '#ff2a85';
    const accentColor = cfg.accent_color || '#00f5d4';
    const skinColor = cfg.skin_color || '#f0c8a0';
    const hairColor = cfg.hair_color || '#1f2937';
    const bodyStyle = cfg.body_style || 'brawler';

    // Legs
    g.fillStyle = '#0b0718';
    g.fillRect(cx - 7 * scale - stride, cy + 5 * scale, 6 * scale, 10 * scale);
    g.fillRect(cx + 1 * scale + stride, cy + 5 * scale, 6 * scale, 10 * scale);
    g.fillStyle = bodyStyle === 'wizard' ? bodyColor : '#1f2937';
    g.fillRect(cx - 6 * scale - stride, cy + 6 * scale, 4 * scale, 8 * scale);
    g.fillRect(cx + 2 * scale + stride, cy + 6 * scale, 4 * scale, 8 * scale);
    g.fillStyle = accentColor;
    g.fillRect(cx - 6 * scale - stride, cy + 11 * scale, 5 * scale, 3 * scale);
    g.fillRect(cx + 2 * scale + stride, cy + 11 * scale, 5 * scale, 3 * scale);

    // Torso
    g.fillStyle = '#0b0718';
    g.fillRect(cx - 8 * scale, cy - 7 * scale - bob, 16 * scale, 14 * scale);
    g.fillStyle = bodyColor;
    g.fillRect(cx - 7 * scale, cy - 6 * scale - bob, 14 * scale, 12 * scale);
    g.fillStyle = accentColor;
    if (bodyStyle === 'mecha') {
      g.fillRect(cx - 9 * scale, cy - 7 * scale - bob, 4 * scale, 6 * scale);
      g.fillRect(cx + 5 * scale, cy - 7 * scale - bob, 4 * scale, 6 * scale);
    } else if (bodyStyle === 'ninja') {
      g.fillRect(cx - 7 * scale, cy - 6 * scale - bob, 14 * scale, 3 * scale);
      g.fillRect(cx - 13 * scale, cy - 5 * scale - bob, 6 * scale, 3 * scale);
    } else if (bodyStyle === 'wizard') {
      g.fillRect(cx - 2 * scale, cy - 6 * scale - bob, 4 * scale, 12 * scale);
    } else {
      g.fillRect(cx - 7 * scale, cy + 2 * scale - bob, 14 * scale, 3 * scale);
    }

    // Arm + weapon
    const weapon = cfg.weapon || 'gloves';
    g.fillStyle = skinColor;
    g.fillRect(cx + 6 * scale, cy - 4 * scale - bob, 7 * scale, 4 * scale);
    if (weapon === 'gloves') {
      g.fillStyle = accentColor;
      g.fillRect(cx + 11 * scale, cy - 6 * scale - bob, 6 * scale, 7 * scale);
    } else if (weapon === 'katana') {
      g.fillStyle = '#e2e8f0';
      g.fillRect(cx + 13 * scale, cy - 8 * scale - bob, 10 * scale, 3 * scale);
    } else if (weapon === 'laser') {
      g.fillStyle = accentColor;
      g.fillRect(cx + 13 * scale, cy - 5 * scale - bob, 11 * scale, 4 * scale);
    } else if (weapon === 'hammer') {
      g.fillStyle = '#78350f';
      g.fillRect(cx + 12 * scale, cy - 9 * scale - bob, 3 * scale, 10 * scale);
      g.fillStyle = accentColor;
      g.fillRect(cx + 9 * scale, cy - 12 * scale - bob, 9 * scale, 5 * scale);
    } else if (weapon === 'mic') {
      g.fillStyle = '#94a3b8';
      g.fillRect(cx + 12 * scale, cy - 8 * scale - bob, 4 * scale, 4 * scale);
    }

    // Head (Bigger NBA-Jam proportions!)
    const headSize = (fighter.head_mode === 'photo_head' ? 23 : 19) * scale;
    const hx = cx - headSize / 2;
    const hy = cy - (fighter.head_mode === 'photo_head' ? 26 : 23) * scale - bob;

    if (fighter.head_mode === 'photo_head' && fighter.photo_head_b64) {
      if (photoPreviewSrc !== fighter.photo_head_b64) {
        photoPreviewSrc = fighter.photo_head_b64;
        photoPreviewImg = new Image();
        photoPreviewImg.src = fighter.photo_head_b64;
      }
      if (photoPreviewImg && photoPreviewImg.complete && photoPreviewImg.naturalWidth > 0) {
        g.imageSmoothingEnabled = false;
        g.drawImage(photoPreviewImg, Math.round(hx), Math.round(hy), Math.round(headSize), Math.round(headSize));
        return;
      }
    }

    // Crisp SNES-style trait head (used for both Manual & AI 8-Bit Avatar modes!)
    const s = headSize / 16;
    g.fillStyle = '#0b0718';
    g.fillRect(hx + 2 * s, hy + 2 * s, 12 * s, 12 * s);
    g.fillStyle = skinColor;
    g.fillRect(hx + 3 * s, hy + 3 * s, 10 * s, 10 * s);
    // Subtle cheek/forehead highlight
    g.fillStyle = 'rgba(255,255,255,0.18)';
    g.fillRect(hx + 4 * s, hy + 4 * s, 4 * s, 2 * s);
    g.fillStyle = hairColor;
    const hs = cfg.hair_style || 'spiky';
    if (hs === 'bald') {
      g.fillStyle = 'rgba(255,255,255,0.45)';
      g.fillRect(hx + 5 * s, hy + 3.5 * s, 4 * s, 1.5 * s);
    } else if (hs === 'short') {
      g.fillRect(hx + 2 * s, hy + 1.5 * s, 12 * s, 3 * s);
      g.fillRect(hx + 2 * s, hy + 3 * s, 2 * s, 3 * s);
    } else if (hs === 'spiky') {
      g.fillRect(hx + 2 * s, hy + 1 * s, 12 * s, 4 * s);
      g.fillRect(hx + 3 * s, hy - 1 * s, 3 * s, 3 * s);
      g.fillRect(hx + 7 * s, hy - 2 * s, 3 * s, 4 * s);
      g.fillRect(hx + 11 * s, hy, 3 * s, 3 * s);
    } else if (hs === 'mohawk') {
      g.fillRect(hx + 6 * s, hy - 2 * s, 4 * s, 6 * s);
    } else if (hs === 'afro') {
      g.fillRect(hx, hy, 16 * s, 6 * s);
    } else if (hs === 'bob') {
      g.fillRect(hx + 2 * s, hy + 1 * s, 12 * s, 4 * s);
      g.fillRect(hx + 1 * s, hy + 3 * s, 2 * s, 9 * s);
      g.fillRect(hx + 13 * s, hy + 3 * s, 2 * s, 9 * s);
    } else if (hs === 'cap') {
      g.fillRect(hx + 2 * s, hy + 1 * s, 12 * s, 4 * s);
      g.fillStyle = accentColor;
      g.fillRect(hx + 9 * s, hy + 3 * s, 7 * s, 2 * s);
    } else if (hs === 'helmet') {
      g.fillRect(hx + 1 * s, hy + 1 * s, 14 * s, 12 * s);
      g.fillStyle = accentColor;
      g.fillRect(hx + 6 * s, hy + 5 * s, 8 * s, 4 * s);
    } else if (hs === 'bandana') {
      g.fillRect(hx + 2 * s, hy + 1 * s, 12 * s, 3 * s);
      g.fillStyle = accentColor;
      g.fillRect(hx + 2 * s, hy + 3 * s, 12 * s, 2 * s);
    } else if (hs === 'crown') {
      g.fillRect(hx + 2 * s, hy + 2 * s, 12 * s, 3 * s);
      g.fillStyle = '#facc15';
      g.fillRect(hx + 3 * s, hy - 1 * s, 10 * s, 3 * s);
      g.fillRect(hx + 3 * s, hy - 3 * s, 2 * s, 2 * s);
      g.fillRect(hx + 7 * s, hy - 3 * s, 2 * s, 2 * s);
      g.fillRect(hx + 11 * s, hy - 3 * s, 2 * s, 2 * s);
    }
    if (hs !== 'helmet') {
      g.fillStyle = '#ffffff';
      g.fillRect(hx + 7 * s, hy + 6 * s, 3 * s, 3 * s);
      g.fillRect(hx + 11 * s, hy + 6 * s, 2 * s, 3 * s);
      g.fillStyle = '#0b0718';
      g.fillRect(hx + 8 * s, hy + 7 * s, 2 * s, 2 * s);
      g.fillRect(hx + 11.5 * s, hy + 7 * s, 1.5 * s, 2 * s);
      // Glasses!
      if (cfg.has_glasses) {
        g.fillStyle = '#111827';
        g.fillRect(hx + 6 * s, hy + 5.5 * s, 4.5 * s, 1 * s);
        g.fillRect(hx + 6 * s, hy + 9 * s, 4.5 * s, 1 * s);
        g.fillRect(hx + 6 * s, hy + 5.5 * s, 1 * s, 4 * s);
        g.fillRect(hx + 10 * s, hy + 5.5 * s, 1 * s, 4 * s);
        g.fillRect(hx + 10.5 * s, hy + 6.5 * s, 3 * s, 1 * s);
        g.fillStyle = 'rgba(0, 245, 212, 0.38)';
        g.fillRect(hx + 7 * s, hy + 6.5 * s, 3 * s, 2.5 * s);
      }
      // Beard!
      if (cfg.has_beard) {
        g.fillStyle = hairColor;
        g.fillRect(hx + 4 * s, hy + 10.5 * s, 8 * s, 3 * s);
        g.fillRect(hx + 6 * s, hy + 9.5 * s, 6 * s, 1.5 * s);
      }
      g.fillStyle = '#ffffff';
      g.fillRect(hx + 8 * s, hy + 11 * s, 3.5 * s, 1.2 * s);
    }
  }

  function renderSwatchRow(containerId, colors, currentVal, configKey) {
    const el = document.getElementById(containerId);
    if (!el) return;
    el.innerHTML = colors.map(col => {
      const sel = (currentVal || '').toLowerCase() === col.toLowerCase();
      return `
        <button
          type="button"
          onclick="updateCreatorConfig('${configKey}', '${col}')"
          class="w-7 h-7 border-2 ${sel ? 'border-white scale-110' : 'border-gray-700'}"
          style="background:${col};"
        ></button>
      `;
    }).join('');
  }

  function refreshCreatorUi() {
    if (!myFighter) return;
    const cfg = myFighter.config || {};
    const nameInput = document.getElementById('creatorNameInput');
    if (nameInput && nameInput.value !== myFighter.fighter_name) {
      nameInput.value = myFighter.fighter_name || '';
    }
    const bodySel = document.getElementById('creatorBodySelect');
    const hairSel = document.getElementById('creatorHairSelect');
    const wepSel = document.getElementById('creatorWeaponSelect');
    const spSel = document.getElementById('creatorSpecialSelect');
    if (bodySel) bodySel.value = cfg.body_style || 'brawler';
    if (hairSel) hairSel.value = cfg.hair_style || 'spiky';
    if (wepSel) wepSel.value = cfg.weapon || 'gloves';
    if (spSel) spSel.value = cfg.special_move || 'fireball';

    const glBtn = document.getElementById('toggleGlassesBtn');
    const bdBtn = document.getElementById('toggleBeardBtn');
    if (glBtn) {
      glBtn.textContent = cfg.has_glasses ? 'GLASSES: ON' : 'GLASSES: OFF';
      glBtn.className = `retro-btn py-1.5 text-[7px] ${cfg.has_glasses ? 'bg-[#00f5d4] text-black' : 'bg-[#1b113a] text-gray-300'}`;
    }
    if (bdBtn) {
      bdBtn.textContent = cfg.has_beard ? 'BEARD: ON' : 'BEARD: OFF';
      bdBtn.className = `retro-btn py-1.5 text-[7px] ${cfg.has_beard ? 'bg-[#00f5d4] text-black' : 'bg-[#1b113a] text-gray-300'}`;
    }

    const hm = myFighter.head_mode || 'manual';
    const bM = document.getElementById('headModeBtnManual');
    const bP = document.getElementById('headModeBtnPhoto');
    const bA = document.getElementById('headModeBtnAi');
    if (bM) bM.className = `retro-btn py-1.5 text-[7px] ${hm === 'manual' ? 'bg-[#00f5d4] text-black' : 'bg-[#1b113a] text-gray-300'}`;
    if (bP) bP.className = `retro-btn py-1.5 text-[7px] ${hm === 'photo_head' ? 'bg-pink-600 text-white' : 'bg-[#1b113a] text-gray-300'}`;
    if (bA) bA.className = `retro-btn py-1.5 text-[7px] ${hm === 'ai_avatar' ? 'bg-amber-400 text-black' : 'bg-[#1b113a] text-gray-300'}`;

    renderSwatchRow('swatchesSkin', SKIN_SWATCHES, cfg.skin_color, 'skin_color');
    renderSwatchRow('swatchesHair', HAIR_SWATCHES, cfg.hair_color, 'hair_color');
    renderSwatchRow('swatchesPrimary', PRIMARY_SWATCHES, cfg.primary_color, 'primary_color');
    renderSwatchRow('swatchesAccent', ACCENT_SWATCHES, cfg.accent_color, 'accent_color');

    const lobbyName = document.getElementById('lobbyMyFighterName');
    const lobbyMeta = document.getElementById('lobbyMyFighterMeta');
    if (lobbyName) lobbyName.textContent = myFighter.fighter_name || 'FIGHTER';
    if (lobbyMeta) {
      const modeLbl = hm === 'photo_head' ? 'SELFIE' : (hm === 'ai_avatar' ? 'AI 8-BIT' : 'MANUAL');
      lobbyMeta.textContent = `${modeLbl} // ${(cfg.body_style || 'brawler').toUpperCase()} // ${(cfg.special_move || 'fireball').replace('_', ' ').toUpperCase()}`;
    }
  }

  async function loadMyFighter() {
    try {
      const res = await fetch(`/api/fighter?client_id=${encodeURIComponent(CLIENT_ID)}`);
      const data = await res.json();
      if (data.ok && data.fighter) {
        myFighter = data.fighter;
        refreshCreatorUi();
      }
    } catch (err) {
      console.debug('Load fighter error:', err);
    }
  }

  // ---- Creator Global Handlers ----
  window.openFighterCreator = function (show) {
    creatorOpen = !!show;
    updateBrawlViewVisibility();
    if (creatorOpen) refreshCreatorUi();
  };

  window.syncFighterNameFromDj = function (djName, fromUserAction = false) {
    if (!myFighter || !djName) return;
    // Never overwrite what the user is actively typing in Fighter Garage on a passive state_sync
    if (creatorOpen && !fromUserAction) return;
    if (myFighter.fighter_name !== djName) {
      myFighter.fighter_name = djName;
      refreshCreatorUi();
    }
  };

  window.updateCreatorField = function (field, val) {
    if (!myFighter) return;
    myFighter[field] = String(val || '').slice(0, 20);
  };

  window.updateCreatorConfig = function (key, val) {
    if (!myFighter) return;
    myFighter.config = myFighter.config || {};
    myFighter.config[key] = val;
    refreshCreatorUi();
  };

  window.setCreatorHeadMode = function (mode) {
    if (!myFighter) return;
    if (mode === 'photo_head' && !myFighter.photo_head_b64) {
      showToast('TAKE OR UPLOAD A PHOTO FIRST!', true);
      return;
    }
    myFighter.head_mode = mode;
    refreshCreatorUi();
  };

  window.toggleCreatorTrait = function (key) {
    if (!myFighter) return;
    myFighter.config = myFighter.config || {};
    myFighter.config[key] = !myFighter.config[key];
    refreshCreatorUi();
  };

  window.randomizeFighter = function () {
    if (!myFighter) return;
    const pick = (arr) => arr[Math.floor(Math.random() * arr.length)];
    myFighter.config = myFighter.config || {};
    myFighter.config.body_style = pick(['brawler', 'ninja', 'mecha', 'wizard']);
    myFighter.config.hair_style = pick(['bald', 'short', 'spiky', 'mohawk', 'bob', 'afro', 'cap', 'helmet', 'bandana', 'crown']);
    myFighter.config.has_glasses = Math.random() < 0.3;
    myFighter.config.has_beard = Math.random() < 0.25;
    myFighter.config.weapon = pick(['gloves', 'katana', 'laser', 'hammer', 'mic', 'none']);
    myFighter.config.special_move = pick(['fireball', 'uppercut_dash', 'ground_slam', 'sonic_wave']);
    myFighter.config.skin_color = pick(SKIN_SWATCHES);
    myFighter.config.hair_color = pick(HAIR_SWATCHES);
    myFighter.config.primary_color = pick(PRIMARY_SWATCHES);
    myFighter.config.accent_color = pick(ACCENT_SWATCHES);
    refreshCreatorUi();
  };

  // ---- Interactive Drag-to-Pan + Zoom Face Cropper ----
  let cropImg = null;
  let cropZoom = 1.4;
  let cropOffX = 0;
  let cropOffY = 0;
  let cropDragging = false;
  let cropDragStartX = 0;
  let cropDragStartY = 0;
  let cropStartOffX = 0;
  let cropStartOffY = 0;
  let cropUserMoved = false;

  function drawCropCanvas() {
    const c = document.getElementById('photoCropCanvas');
    if (!c || !cropImg) return;
    const g = c.getContext('2d');
    const size = c.width;
    g.clearRect(0, 0, size, size);
    g.fillStyle = '#090518';
    g.fillRect(0, 0, size, size);

    const baseScale = Math.max(size / cropImg.width, size / cropImg.height);
    const drawW = cropImg.width * baseScale * cropZoom;
    const drawH = cropImg.height * baseScale * cropZoom;
    const dx = (size - drawW) / 2 + cropOffX;
    const dy = (size - drawH) / 2 + cropOffY;
    g.drawImage(cropImg, dx, dy, drawW, drawH);

    // Dim area outside the head oval guide
    g.save();
    g.fillStyle = 'rgba(9, 5, 24, 0.55)';
    g.beginPath();
    g.rect(0, 0, size, size);
    g.ellipse(size / 2, size / 2, size * 0.39, size * 0.43, 0, 0, Math.PI * 2, true);
    g.fill('evenodd');
    g.strokeStyle = '#00f5d4';
    g.lineWidth = 3;
    g.setLineDash([6, 4]);
    g.beginPath();
    g.ellipse(size / 2, size / 2, size * 0.39, size * 0.43, 0, 0, Math.PI * 2);
    g.stroke();
    g.restore();
  }

  function bindCropperGestures() {
    const c = document.getElementById('photoCropCanvas');
    if (!c || c._cropBound) return;
    c._cropBound = true;
    c.addEventListener('pointerdown', (e) => {
      e.preventDefault();
      cropDragging = true;
      cropUserMoved = true;
      cropDragStartX = e.clientX;
      cropDragStartY = e.clientY;
      cropStartOffX = cropOffX;
      cropStartOffY = cropOffY;
      try { c.setPointerCapture(e.pointerId); } catch (err) {}
    });
    c.addEventListener('pointermove', (e) => {
      if (!cropDragging) return;
      cropOffX = cropStartOffX + (e.clientX - cropDragStartX);
      cropOffY = cropStartOffY + (e.clientY - cropDragStartY);
      drawCropCanvas();
    });
    const endDrag = () => { cropDragging = false; };
    c.addEventListener('pointerup', endDrag);
    c.addEventListener('pointercancel', endDrag);
  }

  window.updatePhotoCropZoom = function (val) {
    cropZoom = Math.max(1, Math.min(3.5, Number(val) || 1.4));
    cropUserMoved = true;
    const lbl = document.getElementById('photoCropZoomLbl');
    if (lbl) lbl.textContent = `${cropZoom.toFixed(1)}x`;
    drawCropCanvas();
  };

  window.cancelPhotoCrop = function () {
    cropImg = null;
    const panel = document.getElementById('photoCropperPanel');
    if (panel) panel.classList.add('hidden');
  };

  window.handleFighterPhotoUpload = function (e) {
    const file = e.target && e.target.files && e.target.files[0];
    if (!file || !myFighter) return;
    const reader = new FileReader();
    reader.onload = () => {
      const img = new Image();
      img.onload = () => {
        cropImg = img;
        cropZoom = 1.4;
        cropOffX = 0;
        cropOffY = 18; // slightly bias upward toward head/face
        cropUserMoved = false;
        const slider = document.getElementById('photoCropZoom');
        const lbl = document.getElementById('photoCropZoomLbl');
        if (slider) slider.value = '1.4';
        if (lbl) lbl.textContent = '1.4x';
        const panel = document.getElementById('photoCropperPanel');
        if (panel) panel.classList.remove('hidden');
        bindCropperGestures();
        drawCropCanvas();
      };
      img.src = reader.result;
    };
    reader.readAsDataURL(file);
    if (e.target) e.target.value = '';
  };

  window.applyPhotoCrop = async function () {
    if (!cropImg || !myFighter) return;
    const btn = document.getElementById('applyPhotoCropBtn');
    const statusEl = document.getElementById('creatorPhotoStatus');
    const removeBg = !!(document.getElementById('photoRemoveBgCheck') && document.getElementById('photoRemoveBgCheck').checked);

    if (btn) { btn.textContent = 'CUTTING...'; btn.disabled = true; }
    if (statusEl) {
      statusEl.textContent = 'REMOVING BACKGROUND & MATCHING 8-BIT TRAITS...';
      statusEl.classList.remove('hidden');
    }

    try {
      // Export clean 360x360 JPEG matching the exact user pan/zoom crop
      const outSize = 360;
      const previewSize = 220;
      const c = document.createElement('canvas');
      c.width = outSize;
      c.height = outSize;
      const g = c.getContext('2d');
      const ratio = outSize / previewSize;
      const baseScale = Math.max(previewSize / cropImg.width, previewSize / cropImg.height);
      const drawW = cropImg.width * baseScale * cropZoom * ratio;
      const drawH = cropImg.height * baseScale * cropZoom * ratio;
      const dx = (outSize - drawW) / 2 + cropOffX * ratio;
      const dy = (outSize - drawH) / 2 + cropOffY * ratio;
      g.fillStyle = '#090518';
      g.fillRect(0, 0, outSize, outSize);
      g.drawImage(cropImg, dx, dy, drawW, drawH);
      const dataUrl = c.toDataURL('image/jpeg', 0.90);

      const res = await fetch('/api/fighter/from-photo', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          client_id: CLIENT_ID,
          image_data: dataUrl,
          user_cropped: cropUserMoved,
          remove_bg: removeBg,
        }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        throw new Error(data.detail || 'Photo upload failed');
      }

      myFighter.photo_head_b64 = data.photo_head_b64 || '';
      photoPreviewSrc = ''; // force fresh Image decode
      if (data.ai_config) {
        myFighter.config = { ...(myFighter.config || {}), ...data.ai_config };
      }
      if (data.suggested_name && (!myFighter.fighter_name || myFighter.fighter_name.includes('_'))) {
        myFighter.fighter_name = data.suggested_name;
      }
      myFighter.head_mode = 'photo_head';
      window.cancelPhotoCrop();
      refreshCreatorUi();

      if (statusEl) {
        statusEl.textContent = data.ai_source && data.ai_source.startsWith('gemini')
          ? 'HEAD CUT OUT! TOGGLE [SELFIE HEAD] OR [AI 8-BIT] BELOW!'
          : 'HEAD CUT OUT! TAP SAVE FIGHTER WHEN READY!';
      }
      showToast('HEAD CUTOUT READY! TAP SAVE FIGHTER!');
    } catch (err) {
      if (statusEl) statusEl.textContent = 'PHOTO FAILED — TRY ANOTHER IMAGE.';
      showToast('PHOTO PROCESSING FAILED', true);
    } finally {
      if (btn) { btn.textContent = 'CUT OUT HEAD!'; btn.disabled = false; }
    }
  };

  window.saveFighterProfile = async function () {
    if (!myFighter) return;
    const prevDj = (document.getElementById('djUsername') && document.getElementById('djUsername').textContent || '').trim();
    const btn = document.getElementById('saveFighterBtn');
    if (btn) btn.textContent = 'SAVING...';
    try {
      const res = await fetch('/api/fighter', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          client_id: CLIENT_ID,
          fighter_name: myFighter.fighter_name || 'FIGHTER',
          head_mode: myFighter.head_mode || 'manual',
          config: myFighter.config || {},
          photo_head_b64: myFighter.photo_head_b64 || '',
        }),
      });
      const data = await res.json();
      if (res.ok && data.ok) {
        if (prevDj && data.fighter && prevDj !== data.fighter.fighter_name && typeof window.pushUsernameHistory === 'function') {
          window.pushUsernameHistory(prevDj);
        }
        myFighter = data.fighter;
        if (myFighter && myFighter.fighter_name) {
          const djEl = document.getElementById('djUsername');
          if (djEl) djEl.textContent = myFighter.fighter_name;
          localStorage.setItem('jukebox_username', myFighter.fighter_name);
        }
        refreshCreatorUi();
        showToast(`SAVED: ${myFighter.fighter_name}!`);
        creatorOpen = false;
        updateBrawlViewVisibility();
        window.loadPartyRoster();
      } else {
        showToast('FAILED TO SAVE FIGHTER', true);
      }
    } catch (err) {
      showToast('FAILED TO SAVE FIGHTER', true);
    } finally {
      if (btn) btn.textContent = 'SAVE FIGHTER';
    }
  };

  // ---- Arena Lobby REST Actions ----
  async function postArena(path, body = {}) {
    try {
      const res = await fetch(path, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ client_id: CLIENT_ID, ...body }),
      });
      const data = await res.json();
      if (data.message) showToast(data.message, !data.ok);
      if (data.arena) window.syncMobileArenaState(data.arena);
    } catch (err) {
      showToast('ARENA COMMAND FAILED', true);
    }
  }

  window.arenaJoin = () => postArena('/api/arena/join');
  window.arenaSolo = (bots = 1) => postArena('/api/arena/solo', { bot_count: bots });
  window.arenaLeave = () => {
    activePointers = {};
    recomputePadFromPointers();
    postArena('/api/arena/leave');
  };
  window.arenaAddBot = (sourceClientId = null) => postArena('/api/arena/bot', { action: 'add', source_client_id: sourceClientId });
  window.arenaRemoveBot = () => postArena('/api/arena/bot', { action: 'remove' });
  window.arenaSetStage = (stage) => postArena('/api/arena/stage', { stage });
  window.arenaStart = () => postArena('/api/arena/start');
  window.arenaRematch = () => postArena('/api/arena/rematch');

  let lastTauntTs = 0;
  window.arenaSendTaunt = function () {
    const now = Date.now();
    if (now - lastTauntTs < 1400) return;
    lastTauntTs = now;
    if (typeof window.sendMobileWsMessage === 'function') {
      window.sendMobileWsMessage({ type: 'fighter_taunt', text: '' });
    }
    if (navigator.vibrate) {
      try { navigator.vibrate(15); } catch (err) {}
    }
  };

  window.loadPartyRoster = async function () {
    const container = document.getElementById('partyRosterList');
    if (!container) return;
    try {
      const res = await fetch('/api/fighters/roster');
      const data = await res.json();
      const list = (data && data.fighters) || [];
      if (list.length === 0) {
        container.innerHTML = `<div class="text-center text-[7px] text-gray-500 py-3">NO SAVED FIGHTERS YET — CUSTOMIZE YOURS ABOVE!</div>`;
        return;
      }
      const inLobby = arenaState && arenaState.status === 'lobby';
      container.innerHTML = list.map(f => {
        const isMine = f.client_id === CLIENT_ID;
        const thumb = (f.head_mode === 'photo_head' && f.photo_head_b64)
          ? `<img src="${f.photo_head_b64}" class="w-8 h-8 border border-white shrink-0" style="image-rendering:pixelated;" />`
          : `<div class="w-8 h-8 border border-white flex items-center justify-center text-[7px] shrink-0" style="background:${(f.config && f.config.primary_color) || '#ff2a85'};color:#fff;">8B</div>`;
        return `
          <div class="p-2 bg-black/75 border border-gray-700 flex items-center justify-between gap-2">
            <div class="flex items-center gap-2 min-w-0 flex-1">
              ${thumb}
              <div class="min-w-0">
                <div class="text-[8px] text-white truncate">${escapeHtml(f.fighter_name)}${isMine ? ' (YOU)' : ''}</div>
                <div class="text-[6px] text-amber-300">&#9876; ${f.arena_wins || 0} WINS // ${f.arena_kos || 0} KOs</div>
              </div>
            </div>
            <div class="flex items-center gap-1 shrink-0">
              ${!isMine ? `
                <button type="button" onclick="adoptPartyFighter('${escapeHtml(f.client_id)}')" class="retro-btn px-2 py-1 bg-[#00f5d4] text-black text-[7px]">
                  USE
                </button>
              ` : ''}
              <button type="button" onclick="fightRosterAsCpu('${escapeHtml(f.client_id)}')" class="retro-btn px-2 py-1 ${inLobby ? 'bg-pink-600 text-white' : 'bg-[#1b113a] text-pink-400'} text-[7px]">
                +CPU
              </button>
            </div>
          </div>
        `;
      }).join('');
    } catch (err) {}
  };

  window.adoptPartyFighter = async function (sourceClientId) {
    try {
      const res = await fetch('/api/fighter/adopt', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ client_id: CLIENT_ID, source_client_id: sourceClientId }),
      });
      const data = await res.json();
      if (res.ok && data.ok && data.fighter) {
        myFighter = data.fighter;
        refreshCreatorUi();
        showToast(`EQUIPPED FIGHTER: ${myFighter.fighter_name}!`);
        window.loadPartyRoster();
      }
    } catch (err) {
      showToast('COULD NOT EQUIP FIGHTER', true);
    }
  };

  window.fightRosterAsCpu = async function (sourceClientId) {
    // If not in lobby yet, join first so adding this friend as a CPU works in 1 tap!
    if (!arenaState || arenaState.status !== 'lobby') {
      await postArena('/api/arena/join');
    }
    await window.arenaAddBot(sourceClientId);
  };

  // ---- View Switching & Lobby Rendering ----
  function isMeInArena() {
    if (!arenaState || !Array.isArray(arenaState.seats)) return false;
    return arenaState.seats.some(s => s.client_id === CLIENT_ID && !s.is_bot);
  }

  function updateBrawlViewVisibility() {
    const locked = document.getElementById('brawlLockedBanner');
    const padView = document.getElementById('brawlGamepadView');
    const lobbyView = document.getElementById('brawlLobbyView');
    const creatorView = document.getElementById('brawlCreatorView');
    if (!padView || !lobbyView || !creatorView) return;

    const enabled = !arenaState || arenaState.enabled !== false;
    if (locked) locked.classList.toggle('hidden', enabled);
    if (!enabled) {
      document.body.classList.remove('gamepad-focus');
      padView.classList.add('hidden');
      lobbyView.classList.add('hidden');
      creatorView.classList.add('hidden');
      return;
    }

    const inActiveMatch = arenaState && arenaState.status === 'playing' && isMeInArena() && currentTab === 'brawl';
    document.body.classList.toggle('gamepad-focus', !!inActiveMatch);
    if (inActiveMatch) {
      creatorOpen = false;
      padView.classList.remove('hidden');
      lobbyView.classList.add('hidden');
      creatorView.classList.add('hidden');
    } else if (creatorOpen) {
      padView.classList.add('hidden');
      lobbyView.classList.add('hidden');
      creatorView.classList.remove('hidden');
    } else {
      padView.classList.add('hidden');
      lobbyView.classList.remove('hidden');
      creatorView.classList.add('hidden');
    }
  }

  function renderArenaLobbyUi() {
    if (!arenaState) return;
    const status = arenaState.status || 'idle';
    const badge = document.getElementById('mobileArenaStatusBadge');
    if (badge) {
      badge.textContent = status.toUpperCase();
      badge.className = `px-2 py-0.5 text-[7px] ${
        status === 'playing' ? 'bg-pink-600 text-white' : (status === 'lobby' ? 'bg-amber-400 text-black' : 'bg-gray-800 text-[#00f5d4]')
      }`;
    }

    // Highlight selected stage
    document.querySelectorAll('#mobileStageButtons button').forEach(b => {
      const active = b.getAttribute('data-stage') === arenaState.stage;
      b.className = `retro-btn py-1.5 text-[7px] ${active ? 'bg-[#00f5d4] text-black' : 'bg-[#1b113a] text-gray-300'}`;
    });

    // Render 4 seats
    const seats = arenaState.seats || [];
    const seatsEl = document.getElementById('mobileArenaSeats');
    if (seatsEl) {
      const html = [];
      for (let i = 0; i < 4; i++) {
        const s = seats[i];
        if (s) {
          const isMe = s.client_id === CLIENT_ID;
          html.push(`
            <div class="p-2 bg-black/80 border-2 flex items-center gap-2 min-w-0" style="border-color:${s.slot_color}">
              ${s.head_mode === 'photo_head' && s.photo_head_b64
                ? `<img src="${s.photo_head_b64}" class="w-7 h-7 border border-white shrink-0" style="image-rendering:pixelated;" />`
                : `<div class="w-7 h-7 border border-white flex items-center justify-center text-[7px] shrink-0" style="background:${(s.config && s.config.primary_color) || '#ff2a85'};color:#fff;">${s.is_bot ? 'CPU' : 'P' + (i + 1)}</div>`
              }
              <div class="min-w-0 flex-1">
                <div class="text-[8px] text-white truncate">${escapeHtml(s.fighter_name)}${isMe ? ' (YOU)' : ''}</div>
                <div class="text-[6px]" style="color:${s.slot_color}">${s.is_bot ? 'CPU BOT' : 'HUMAN'}</div>
              </div>
            </div>
          `);
        } else {
          html.push(`
            <div class="p-2 bg-black/40 border border-dashed border-gray-700 text-center text-[7px] text-gray-600">
              SLOT ${i + 1} OPEN
            </div>
          `);
        }
      }
      seatsEl.innerHTML = html.join('');
    }

    // Context-aware action buttons
    const actEl = document.getElementById('mobileArenaActions');
    if (!actEl) return;
    const meIn = isMeInArena();

    if (status === 'playing' && !meIn) {
      actEl.innerHTML = `
        <div class="p-2.5 bg-black/70 border border-pink-500 text-center text-[8px] text-amber-300">
          MATCH IN PROGRESS ON THE TV! WAIT FOR THE NEXT ROUND.
        </div>
      `;
    } else if (status === 'results') {
      const winner = arenaState.results && arenaState.results.rankings && arenaState.results.rankings[0];
      actEl.innerHTML = `
        <div class="p-2.5 bg-black/80 border-2 border-amber-400 text-center text-[9px] text-amber-300">
          WINNER: ${winner ? escapeHtml(winner.fighter_name) : 'CHAMPION'}!
        </div>
        <div class="grid grid-cols-2 gap-2">
          <button type="button" onclick="arenaRematch()" class="retro-btn py-3 bg-[#00f5d4] text-black text-[9px]">REMATCH!</button>
          <button type="button" onclick="arenaJoin()" class="retro-btn py-3 bg-pink-600 text-white text-[9px]">NEW LOBBY</button>
        </div>
      `;
    } else if (status === 'lobby' && meIn) {
      actEl.innerHTML = `
        <button type="button" onclick="arenaStart()" class="retro-btn w-full py-3.5 bg-emerald-400 text-black text-[10px]">
          &#9876; START FIGHT! (${seats.length}/4)
        </button>
        <div class="grid grid-cols-3 gap-1.5">
          <button type="button" onclick="arenaAddBot()" class="retro-btn py-2 bg-[#1b113a] text-[#00f5d4] text-[7px]">+ CPU BOT</button>
          <button type="button" onclick="arenaRemoveBot()" class="retro-btn py-2 bg-[#1b113a] text-amber-300 text-[7px]">- CPU BOT</button>
          <button type="button" onclick="arenaLeave()" class="retro-btn py-2 bg-red-600 text-white text-[7px]">LEAVE</button>
        </div>
      `;
    } else {
      actEl.innerHTML = `
        <button type="button" onclick="arenaJoin()" class="retro-btn w-full py-3 bg-[#00f5d4] text-black text-[9px]">
          ${status === 'lobby' ? '&#9876; JOIN LIVE LOBBY (' + seats.length + '/4)' : '&#9876; OPEN MULTIPLAYER LOBBY (1-4P)'}
        </button>
        <div class="grid grid-cols-2 gap-2">
          <button type="button" onclick="arenaSolo(1)" class="retro-btn py-2.5 bg-pink-600 text-white text-[8px]">
            1V1 VS CPU
          </button>
          <button type="button" onclick="arenaSolo(3)" class="retro-btn py-2.5 bg-amber-400 text-black text-[8px]">
            4P CHAOS VS CPUs
          </button>
        </div>
      `;
    }
  }

  window.syncMobileArenaState = function (state) {
    arenaState = state;
    // Highlight BRAWL tab subtly when a lobby is open!
    const brawlBtn = document.getElementById('tabBtnBrawl');
    if (brawlBtn && currentTab !== 'brawl') {
      if (state && state.status === 'lobby') {
        brawlBtn.className = 'retro-btn py-2.5 text-[8px] text-center bg-amber-400 text-black border-white';
      } else {
        brawlBtn.className = 'retro-btn py-2.5 text-[8px] text-center tab-inactive';
      }
    }

    // Auto-switch into BRAWL gamepad when a match starts that includes this phone!
    if (state && state.status === 'playing' && isMeInArena() && currentTab !== 'brawl') {
      switchTab('brawl');
    }

    renderArenaLobbyUi();
    updateBrawlViewVisibility();
  };

  window.handleMobileArenaHud = function (msg) {
    if (!msg || !Array.isArray(msg.fighters)) return;
    const me = msg.fighters.find(f => f.client_id === CLIENT_ID);
    if (!me) return;

    const nameEl = document.getElementById('padFighterName');
    const pctEl = document.getElementById('padPct');
    const stocksEl = document.getElementById('padStocks');
    const kosEl = document.getElementById('padKos');
    const spBar = document.getElementById('padSpecialBar');
    const spTxt = document.getElementById('padSpecialText');

    if (nameEl) nameEl.textContent = `P${me.slot + 1} ${me.fighter_name}`;
    if (pctEl) {
      pctEl.textContent = `${me.pct}%`;
      pctEl.className = `text-lg leading-none ${me.pct >= 110 ? 'text-red-500' : (me.pct >= 65 ? 'text-amber-400' : 'text-white')}`;
    }
    if (kosEl) kosEl.textContent = `KOs: ${me.kos || 0}`;
    if (stocksEl) {
      stocksEl.innerHTML = Array.from({ length: Math.max(0, me.stocks) })
        .map(() => `<span class="inline-block w-3 h-3 border border-white" style="background:${me.slot_color || '#00f5d4'}"></span>`)
        .join('') || '<span class="text-[8px] text-red-500">ELIMINATED</span>';
    }
    if (spBar) spBar.style.width = `${me.special_pct || 0}%`;
    if (spTxt) spTxt.textContent = me.special_ready ? 'SPECIAL READY!' : 'CHARGING SPECIAL...';

    if (me.rumble && navigator.vibrate) {
      try { navigator.vibrate(30); } catch (err) {}
    }
  };

  window.onBrawlTabOpened = function () {
    if (!myFighter) loadMyFighter();
    renderArenaLobbyUi();
    updateBrawlViewVisibility();
    window.loadPartyRoster();
  };

  // Preview animation loop (only draws when BRAWL tab is visible & not in gamepad)
  setInterval(() => {
    if (currentTab !== 'brawl' || !myFighter) return;
    previewTick++;
    if (creatorOpen) {
      drawMiniFighter('creatorPreviewCanvas', myFighter, previewTick);
    } else if (!arenaState || arenaState.status !== 'playing' || !isMeInArena()) {
      drawMiniFighter('lobbyFighterPreview', myFighter, previewTick);
    }
  }, 100);

  bindTouchGamepad();
  loadMyFighter();
})();
