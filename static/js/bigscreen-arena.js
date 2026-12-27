// =========================================================================
// 8-BIT SMASH ARENA — BIG SCREEN 30FPS PHYSICS, COMBAT, BOT AI & RENDERER
// =========================================================================
(function () {
  const AW = 480;
  const AH = 270;
  const GRAVITY = 0.56;
  const MAX_FALL = 8.4;
  const MOVE_ACCEL = 0.65;
  const MAX_RUN = 3.85;
  const AIR_ACCEL = 0.42;
  const FRICTION = 0.78;
  const JUMP_VEL = -7.9;
  const DOUBLE_JUMP_VEL = -7.2;
  const MATCH_DURATION_SEC = 150;
  const FRAME_MS = 1000 / 30;

  window.arenaModeActive = false;

  const canvas = document.getElementById('arenaCanvas');
  const ctx = canvas ? canvas.getContext('2d') : null;

  let arenaServerState = null;
  let activeMatchId = 0;
  let running = false;
  let matchEnded = false;
  let matchEndCountdown = 0;
  let countdownFrames = 0;
  let announcerBanner = null; // { text, sub, color, life, maxLife }
  let matchTimerSec = MATCH_DURATION_SEC;
  let tickCount = 0;
  let hitstopFrames = 0;
  let shakeMag = 0;
  let lastFrameTs = 0;
  let lastHudSyncTs = 0;

  let fighters = [];
  let projectiles = [];
  let particles = [];
  let koBeams = [];
  let smashStar = null;
  let nextStarTick = 360;

  const inputMap = {}; // client_id -> { left, right, up, down, jump, attack, special, shield }
  const photoImageCache = {}; // dataUrl -> HTMLImageElement

  // ---- Stage Definitions ----
  const STAGE_DEFS = {
    battlefield: {
      name: 'NEON BATTLEFIELD',
      platforms: [
        { x: 86, y: 206, w: 308, h: 16, solid: true },
        { x: 112, y: 154, w: 78, h: 6, solid: false },
        { x: 290, y: 154, w: 78, h: 6, solid: false },
        { x: 196, y: 106, w: 88, h: 6, solid: false },
      ],
      spawns: [
        { x: 140, y: 155 },
        { x: 340, y: 155 },
        { x: 205, y: 80 },
        { x: 275, y: 80 },
      ],
    },
    final_synth: {
      name: 'FINAL SYNTH',
      platforms: [
        { x: 70, y: 206, w: 340, h: 18, solid: true },
      ],
      spawns: [
        { x: 130, y: 165 },
        { x: 350, y: 165 },
        { x: 205, y: 165 },
        { x: 275, y: 165 },
      ],
    },
    rooftop: {
      name: 'ARCADE ROOFTOP',
      platforms: [
        { x: 64, y: 198, w: 118, h: 16, solid: true },
        { x: 298, y: 198, w: 118, h: 16, solid: true },
        { x: 196, y: 156, w: 88, h: 7, solid: false, moving: true, baseY: 156 },
      ],
      spawns: [
        { x: 120, y: 156 },
        { x: 356, y: 156 },
        { x: 220, y: 112 },
        { x: 260, y: 112 },
      ],
    },
  };

  // ---- Lightweight Synthesized 8-Bit SFX (mixed subtly under jukebox music) ----
  function playRetroSfx(kind) {
    try {
      if (typeof audioCtx === 'undefined' || !audioCtx || audioCtx.state !== 'running') return;
      if (typeof masterVolumePct === 'number' && masterVolumePct === 0) return;

      const now = audioCtx.currentTime;
      const osc = audioCtx.createOscillator();
      const gain = audioCtx.createGain();
      osc.connect(gain);
      gain.connect(audioCtx.destination);

      if (kind === 'jump') {
        osc.type = 'square';
        osc.frequency.setValueAtTime(240, now);
        osc.frequency.exponentialRampToValueAtTime(580, now + 0.09);
        gain.gain.setValueAtTime(0.055, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.1);
        osc.start(now);
        osc.stop(now + 0.11);
      } else if (kind === 'hit') {
        osc.type = 'sawtooth';
        osc.frequency.setValueAtTime(190, now);
        osc.frequency.exponentialRampToValueAtTime(55, now + 0.09);
        gain.gain.setValueAtTime(0.09, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.1);
        osc.start(now);
        osc.stop(now + 0.11);
      } else if (kind === 'smash') {
        osc.type = 'square';
        osc.frequency.setValueAtTime(320, now);
        osc.frequency.exponentialRampToValueAtTime(42, now + 0.18);
        gain.gain.setValueAtTime(0.12, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.2);
        osc.start(now);
        osc.stop(now + 0.21);
      } else if (kind === 'special') {
        osc.type = 'triangle';
        osc.frequency.setValueAtTime(480, now);
        osc.frequency.exponentialRampToValueAtTime(880, now + 0.12);
        gain.gain.setValueAtTime(0.08, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.15);
        osc.start(now);
        osc.stop(now + 0.16);
      } else if (kind === 'ko') {
        osc.type = 'sawtooth';
        osc.frequency.setValueAtTime(280, now);
        osc.frequency.exponentialRampToValueAtTime(32, now + 0.36);
        gain.gain.setValueAtTime(0.13, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.38);
        osc.start(now);
        osc.stop(now + 0.4);
      } else if (kind === 'beep') {
        osc.type = 'square';
        osc.frequency.setValueAtTime(520, now);
        gain.gain.setValueAtTime(0.06, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.08);
        osc.start(now);
        osc.stop(now + 0.09);
      } else if (kind === 'go') {
        osc.type = 'square';
        osc.frequency.setValueAtTime(784, now);
        osc.frequency.setValueAtTime(1046, now + 0.08);
        gain.gain.setValueAtTime(0.08, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.22);
        osc.start(now);
        osc.stop(now + 0.24);
      } else if (kind === 'taunt') {
        osc.type = 'triangle';
        osc.frequency.setValueAtTime(660, now);
        osc.frequency.setValueAtTime(880, now + 0.05);
        gain.gain.setValueAtTime(0.055, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.12);
        osc.start(now);
        osc.stop(now + 0.13);
      } else if (kind === 'win') {
        const notes = [523, 659, 784, 1046];
        notes.forEach((freq, idx) => {
          const o = audioCtx.createOscillator();
          const g = audioCtx.createGain();
          o.type = 'square';
          o.frequency.setValueAtTime(freq, now + idx * 0.11);
          g.gain.setValueAtTime(0.07, now + idx * 0.11);
          g.gain.exponentialRampToValueAtTime(0.001, now + idx * 0.11 + 0.14);
          o.connect(g);
          g.connect(audioCtx.destination);
          o.start(now + idx * 0.11);
          o.stop(now + idx * 0.11 + 0.15);
        });
      }
    } catch (err) {}
  }

  function getCachedPhotoImg(dataUrl) {
    if (!dataUrl) return null;
    if (!photoImageCache[dataUrl]) {
      const img = new Image();
      img.src = dataUrl;
      photoImageCache[dataUrl] = img;
    }
    const cached = photoImageCache[dataUrl];
    return cached && cached.complete && cached.naturalWidth > 0 ? cached : null;
  }

  function getStagePalette() {
    const pal = (typeof currentScene !== 'undefined' && currentScene && currentScene.palette)
      ? currentScene.palette
      : {};
    return {
      bg_primary: pal.bg_primary || '#090518',
      bg_secondary: pal.bg_secondary || '#1d1138',
      accent_neon: pal.accent_neon || '#00f5d4',
      pixel_highlight: pal.pixel_highlight || '#ff2a85',
    };
  }

  function escHtml(str) {
    return String(str || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  // ---- Shared Layered 8-Bit Fighter Drawing Routine ----
  function drawHeadMatrix(targetCtx, matrix, x, y, size, cfg, flipX) {
    if (!Array.isArray(matrix)) return;
    const px = size / 16;
    const cmap = {
      1: '#0b0718',
      2: cfg.skin_color || '#f0c8a0',
      3: cfg.hair_color || '#1f2937',
      4: '#ffffff',
      5: cfg.accent_color || '#00f5d4',
    };
    for (let r = 0; r < 16; r++) {
      const row = matrix[r];
      if (!Array.isArray(row)) continue;
      for (let c = 0; c < 16; c++) {
        const idx = row[flipX ? (15 - c) : c];
        if (!idx || !cmap[idx]) continue;
        targetCtx.fillStyle = cmap[idx];
        targetCtx.fillRect(Math.floor(x + c * px), Math.floor(y + r * px), Math.ceil(px), Math.ceil(px));
      }
    }
  }

  function drawManualHead(targetCtx, x, y, size, cfg, flipX, isHurt, isAttacking) {
    const s = size / 16;
    const rx = (cx) => Math.floor(x + (flipX ? (16 - cx) : cx) * s);
    const rw = (cx, cw) => Math.floor(x + (flipX ? (16 - cx - cw) : cx) * s);

    // Outer dark border + face skin
    targetCtx.fillStyle = '#0b0718';
    targetCtx.fillRect(Math.floor(x + 2 * s), Math.floor(y + 2 * s), Math.ceil(12 * s), Math.ceil(12 * s));
    targetCtx.fillStyle = cfg.skin_color || '#f0c8a0';
    targetCtx.fillRect(Math.floor(x + 3 * s), Math.floor(y + 3 * s), Math.ceil(10 * s), Math.ceil(10 * s));

    // Hair / Hat style
    const hc = cfg.hair_color || '#1f2937';
    const ac = cfg.accent_color || '#00f5d4';
    const hs = cfg.hair_style || 'spiky';
    targetCtx.fillStyle = hc;

    if (hs === 'bald') {
      targetCtx.fillStyle = 'rgba(255,255,255,0.45)';
      targetCtx.fillRect(Math.floor(x + 5 * s), Math.floor(y + 3.5 * s), Math.ceil(4 * s), Math.ceil(1.5 * s));
    } else if (hs === 'short') {
      targetCtx.fillRect(Math.floor(x + 2 * s), Math.floor(y + 1.5 * s), Math.ceil(12 * s), Math.ceil(3 * s));
      targetCtx.fillRect(rw(2, 2), Math.floor(y + 3 * s), Math.ceil(2 * s), Math.ceil(3 * s));
    } else if (hs === 'spiky') {
      targetCtx.fillRect(Math.floor(x + 2 * s), Math.floor(y + 1 * s), Math.ceil(12 * s), Math.ceil(4 * s));
      targetCtx.fillRect(Math.floor(x + 3 * s), Math.floor(y - 1 * s), Math.ceil(3 * s), Math.ceil(3 * s));
      targetCtx.fillRect(Math.floor(x + 7 * s), Math.floor(y - 2 * s), Math.ceil(3 * s), Math.ceil(4 * s));
      targetCtx.fillRect(Math.floor(x + 11 * s), Math.floor(y), Math.ceil(3 * s), Math.ceil(3 * s));
    } else if (hs === 'mohawk') {
      targetCtx.fillRect(Math.floor(x + 6 * s), Math.floor(y - 2 * s), Math.ceil(4 * s), Math.ceil(6 * s));
    } else if (hs === 'afro') {
      targetCtx.fillRect(Math.floor(x + 1 * s), Math.floor(y - 1 * s), Math.ceil(14 * s), Math.ceil(7 * s));
      targetCtx.fillRect(Math.floor(x), Math.floor(y + 1 * s), Math.ceil(16 * s), Math.ceil(5 * s));
    } else if (hs === 'bob') {
      targetCtx.fillRect(Math.floor(x + 2 * s), Math.floor(y + 1 * s), Math.ceil(12 * s), Math.ceil(4 * s));
      targetCtx.fillRect(Math.floor(x + 1 * s), Math.floor(y + 3 * s), Math.ceil(2 * s), Math.ceil(9 * s));
      targetCtx.fillRect(Math.floor(x + 13 * s), Math.floor(y + 3 * s), Math.ceil(2 * s), Math.ceil(9 * s));
    } else if (hs === 'cap') {
      targetCtx.fillRect(Math.floor(x + 2 * s), Math.floor(y + 1 * s), Math.ceil(12 * s), Math.ceil(4 * s));
      targetCtx.fillStyle = ac;
      targetCtx.fillRect(rw(9, 7), Math.floor(y + 3 * s), Math.ceil(7 * s), Math.ceil(2 * s));
    } else if (hs === 'helmet') {
      targetCtx.fillRect(Math.floor(x + 1 * s), Math.floor(y + 1 * s), Math.ceil(14 * s), Math.ceil(12 * s));
      targetCtx.fillStyle = ac;
      targetCtx.fillRect(rw(6, 8), Math.floor(y + 5 * s), Math.ceil(8 * s), Math.ceil(4 * s));
    } else if (hs === 'bandana') {
      targetCtx.fillRect(Math.floor(x + 2 * s), Math.floor(y + 1 * s), Math.ceil(12 * s), Math.ceil(3 * s));
      targetCtx.fillStyle = ac;
      targetCtx.fillRect(Math.floor(x + 2 * s), Math.floor(y + 3 * s), Math.ceil(12 * s), Math.ceil(2 * s));
      targetCtx.fillRect(rw(0, 3), Math.floor(y + 4 * s), Math.ceil(3 * s), Math.ceil(3 * s));
    } else if (hs === 'crown') {
      targetCtx.fillRect(Math.floor(x + 2 * s), Math.floor(y + 2 * s), Math.ceil(12 * s), Math.ceil(3 * s));
      targetCtx.fillStyle = '#facc15';
      targetCtx.fillRect(Math.floor(x + 3 * s), Math.floor(y - 1 * s), Math.ceil(10 * s), Math.ceil(3 * s));
      targetCtx.fillRect(Math.floor(x + 3 * s), Math.floor(y - 3 * s), Math.ceil(2 * s), Math.ceil(2 * s));
      targetCtx.fillRect(Math.floor(x + 7 * s), Math.floor(y - 3 * s), Math.ceil(2 * s), Math.ceil(2 * s));
      targetCtx.fillRect(Math.floor(x + 11 * s), Math.floor(y - 3 * s), Math.ceil(2 * s), Math.ceil(2 * s));
    }

    // Eyes, Glasses & Beard (unless wearing helmet visor)
    if (hs !== 'helmet') {
      targetCtx.fillStyle = '#ffffff';
      targetCtx.fillRect(rw(8, 3), Math.floor(y + 6 * s), Math.ceil(3 * s), Math.ceil(3 * s));
      targetCtx.fillStyle = '#0b0718';
      targetCtx.fillRect(rw(9, 2), Math.floor(y + 7 * s), Math.ceil(2 * s), Math.ceil(2 * s));

      if (cfg.has_glasses) {
        targetCtx.fillStyle = '#111827';
        targetCtx.fillRect(rw(7, 5), Math.floor(y + 5.5 * s), Math.ceil(5 * s), Math.ceil(1 * s));
        targetCtx.fillRect(rw(7, 5), Math.floor(y + 9 * s), Math.ceil(5 * s), Math.ceil(1 * s));
        targetCtx.fillRect(rw(7, 1), Math.floor(y + 5.5 * s), Math.ceil(1 * s), Math.ceil(4 * s));
        targetCtx.fillRect(rw(11, 1), Math.floor(y + 5.5 * s), Math.ceil(1 * s), Math.ceil(4 * s));
        targetCtx.fillStyle = 'rgba(0, 245, 212, 0.38)';
        targetCtx.fillRect(rw(8, 3), Math.floor(y + 6.5 * s), Math.ceil(3 * s), Math.ceil(2.5 * s));
      }

      if (cfg.has_beard) {
        targetCtx.fillStyle = hc;
        targetCtx.fillRect(Math.floor(x + 4 * s), Math.floor(y + 10.5 * s), Math.ceil(8 * s), Math.ceil(3 * s));
      }

      // Mouth expression
      targetCtx.fillStyle = isHurt ? '#ef4444' : '#0b0718';
      if (isHurt || isAttacking) {
        targetCtx.fillRect(rw(8, 4), Math.floor(y + 10 * s), Math.ceil(4 * s), Math.ceil(2 * s));
      } else {
        targetCtx.fillRect(rw(8, 3), Math.floor(y + 11 * s), Math.ceil(3 * s), Math.ceil(1 * s));
      }
    }
  }

  function drawFighterCharacter(f) {
    if (f.stocks <= 0) return;
    if (f.invulnFrames > 0 && Math.floor(tickCount / 2) % 2 === 0) return;

    const cfg = f.config || {};
    const flipX = f.facing < 0;
    const isMoving = Math.abs(f.vx) > 0.45;
    const walkPhase = isMoving ? Math.sin(tickCount * 0.55) : 0;
    const bob = f.grounded ? Math.abs(Math.sin(tickCount * 0.25)) * 1.5 : 0;

    const cx = Math.round(f.x);
    const cy = Math.round(f.y);

    ctx.save();

    // Smash Star rainbow aura!
    if (f.starFrames > 0) {
      const auraColors = ['#facc15', '#ff2a85', '#00f5d4', '#a855f7'];
      ctx.strokeStyle = auraColors[Math.floor(tickCount / 2) % auraColors.length];
      ctx.lineWidth = 2;
      ctx.strokeRect(cx - 15, cy - 22, 30, 42);
    }

    // Hurt tumble spin
    if (f.hitstunFrames > 8) {
      ctx.translate(cx, cy);
      ctx.rotate((tickCount * 0.35) * (f.vx >= 0 ? 1 : -1));
      ctx.translate(-cx, -cy);
    }

    const bodyColor = f.flashFrames > 0 ? '#ffffff' : (cfg.primary_color || '#ff2a85');
    const accentColor = f.flashFrames > 0 ? '#ffffff' : (cfg.accent_color || '#00f5d4');
    const skinColor = f.flashFrames > 0 ? '#ffffff' : (cfg.skin_color || '#f0c8a0');
    const bodyStyle = cfg.body_style || 'brawler';

    // 1. Legs (animated stride)
    const legSwing = f.grounded ? Math.round(walkPhase * 4) : 3;
    ctx.fillStyle = '#0b0718';
    ctx.fillRect(cx - 7 - legSwing, cy + 7, 6, 10);
    ctx.fillRect(cx + 1 + legSwing, cy + 7, 6, 10);
    ctx.fillStyle = bodyStyle === 'wizard' ? bodyColor : '#1f2937';
    ctx.fillRect(cx - 6 - legSwing, cy + 8, 4, 8);
    ctx.fillRect(cx + 2 + legSwing, cy + 8, 4, 8);
    // Boots
    ctx.fillStyle = accentColor;
    ctx.fillRect(cx - 6 - legSwing, cy + 13, 5, 3);
    ctx.fillRect(cx + 2 + legSwing, cy + 13, 5, 3);

    // 2. Torso (distinct per body_style)
    ctx.fillStyle = '#0b0718';
    ctx.fillRect(cx - 8, cy - 5 - bob, 16, 14);
    ctx.fillStyle = bodyColor;
    ctx.fillRect(cx - 7, cy - 4 - bob, 14, 12);
    if (bodyStyle === 'mecha') {
      ctx.fillStyle = accentColor;
      ctx.fillRect(cx - 9, cy - 5 - bob, 4, 6);
      ctx.fillRect(cx + 5, cy - 5 - bob, 4, 6);
      ctx.fillRect(cx - 3, cy - 1 - bob, 6, 4);
    } else if (bodyStyle === 'ninja') {
      ctx.fillStyle = accentColor;
      ctx.fillRect(cx - 7, cy - 4 - bob, 14, 3);
      // Flowing ninja scarf tail behind fighter
      const tailDir = flipX ? 1 : -1;
      ctx.fillRect(cx + tailDir * 8, cy - 3 - bob + Math.round(Math.sin(tickCount * 0.4) * 2), 6 * tailDir, 3);
    } else if (bodyStyle === 'wizard') {
      ctx.fillStyle = accentColor;
      ctx.fillRect(cx - 2, cy - 4 - bob, 4, 12);
      ctx.fillStyle = bodyColor;
      ctx.fillRect(cx - 9, cy + 4 - bob, 18, 5);
    } else {
      // Brawler belt & sash
      ctx.fillStyle = accentColor;
      ctx.fillRect(cx - 7, cy + 4 - bob, 14, 3);
    }

    // 3. Attacking Arm & Weapon
    const punchReach = f.attackFrames > 0 ? 11 : 0;
    const armX = flipX ? (cx - 10 - punchReach) : (cx + 5);
    const armW = 6 + punchReach;
    const armY = f.attackType === 'up' ? (cy - 10 - bob) : (cy - 2 - bob);

    ctx.fillStyle = '#0b0718';
    ctx.fillRect(armX - 1, armY - 1, armW + 2, 6);
    ctx.fillStyle = skinColor;
    ctx.fillRect(armX, armY, armW, 4);

    // Weapon visual
    const weapon = cfg.weapon || 'gloves';
    const tipX = flipX ? (armX - 2) : (armX + armW - 2);
    if (weapon === 'gloves') {
      ctx.fillStyle = accentColor;
      ctx.fillRect(tipX - 2, armY - 2, 6, 7);
    } else if (weapon === 'katana') {
      ctx.fillStyle = '#e2e8f0';
      const bladeLen = f.attackFrames > 0 ? 16 : 9;
      ctx.fillRect(flipX ? tipX - bladeLen : tipX + 2, armY - 4, bladeLen, 3);
      ctx.fillStyle = accentColor;
      ctx.fillRect(tipX, armY - 3, 3, 6);
    } else if (weapon === 'laser') {
      ctx.fillStyle = accentColor;
      const beamLen = f.attackFrames > 0 ? 18 : 8;
      ctx.fillRect(flipX ? tipX - beamLen : tipX + 2, armY - 1, beamLen, 4);
      ctx.fillStyle = '#ffffff';
      ctx.fillRect(flipX ? tipX - beamLen : tipX + 2, armY, beamLen, 2);
    } else if (weapon === 'hammer') {
      ctx.fillStyle = '#78350f';
      ctx.fillRect(tipX, armY - 5, 3, 10);
      ctx.fillStyle = accentColor;
      ctx.fillRect(tipX - 3, armY - 8, 9, 6);
    } else if (weapon === 'mic') {
      ctx.fillStyle = '#94a3b8';
      ctx.fillRect(tipX, armY - 4, 4, 4);
      ctx.fillStyle = '#0b0718';
      ctx.fillRect(tipX + 1, armY, 2, 5);
    }

    // 4. Head (Bigger NBA-Jam Pixelated Selfie Head, Bot Pixel Matrix, OR Trait-Rendered 8-Bit Head)
    const isSelfieHead = f.head_mode === 'photo_head' && !!f.photo_head_b64;
    const headSize = isSelfieHead ? 23 : 19;
    const headX = cx - headSize / 2;
    const headY = cy - (isSelfieHead ? 25 : 22) - bob;
    const photoImg = isSelfieHead ? getCachedPhotoImg(f.photo_head_b64) : null;

    if (photoImg) {
      ctx.save();
      ctx.imageSmoothingEnabled = false;
      if (flipX) {
        ctx.translate(Math.round(headX + headSize), Math.round(headY));
        ctx.scale(-1, 1);
        ctx.drawImage(photoImg, 0, 0, headSize, headSize);
      } else {
        ctx.drawImage(photoImg, Math.round(headX), Math.round(headY), headSize, headSize);
      }
      ctx.restore();
    } else if (f.is_bot && f.head_mode === 'ai_avatar' && cfg.ai_head_matrix) {
      drawHeadMatrix(ctx, cfg.ai_head_matrix, headX, headY, headSize, cfg, flipX);
    } else {
      drawManualHead(ctx, headX, headY, headSize, cfg, flipX, f.hitstunFrames > 0, f.attackFrames > 0);
    }

    // 5. Shield Bubble
    if (f.shieldFrames > 0) {
      ctx.strokeStyle = f.slot_color;
      ctx.fillStyle = 'rgba(0, 245, 212, 0.22)';
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(cx, cy - 3, 21, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }

    // 6. Respawn Platform
    if (f.respawnPlatformFrames > 0) {
      ctx.fillStyle = f.slot_color;
      ctx.fillRect(cx - 14, cy + 17, 28, 4);
    }

    ctx.restore();

    // 7. Overhead P1-P4 Tag
    ctx.fillStyle = f.slot_color;
    ctx.beginPath();
    ctx.moveTo(cx, cy - 25 - bob);
    ctx.lineTo(cx - 4, cy - 31 - bob);
    ctx.lineTo(cx + 4, cy - 31 - bob);
    ctx.closePath();
    ctx.fill();

    ctx.font = '7px "Press Start 2P", monospace';
    ctx.textAlign = 'center';
    ctx.fillStyle = '#000000';
    ctx.fillText(f.is_bot ? `CPU` : `P${f.slot + 1}`, cx + 1, cy - 33 - bob);
    ctx.fillStyle = f.slot_color;
    ctx.fillText(f.is_bot ? `CPU` : `P${f.slot + 1}`, cx, cy - 34 - bob);

    // 8. Retro Taunt Speech Bubble
    if (f.tauntFrames > 0 && f.tauntText) {
      ctx.font = '7px "Press Start 2P", monospace';
      const tw = Math.max(38, ctx.measureText(f.tauntText).width + 10);
      const bx = Math.max(4, Math.min(AW - tw - 4, Math.round(cx - tw / 2)));
      const by = Math.max(6, Math.round(cy - 54 - bob));
      ctx.fillStyle = '#0b0718';
      ctx.fillRect(bx - 2, by - 2, tw + 4, 16);
      ctx.fillStyle = '#ffffff';
      ctx.fillRect(bx, by, tw, 12);
      ctx.fillStyle = '#0b0718';
      ctx.textAlign = 'center';
      ctx.fillText(f.tauntText, bx + tw / 2, by + 9);
    }
  }

  // ---- Particles & KO Effects ----
  function spawnHitSparks(x, y, color, count = 10) {
    for (let i = 0; i < count; i++) {
      const ang = Math.random() * Math.PI * 2;
      const spd = 1.5 + Math.random() * 4.5;
      particles.push({
        x, y,
        vx: Math.cos(ang) * spd,
        vy: Math.sin(ang) * spd,
        life: 10 + Math.floor(Math.random() * 12),
        size: Math.random() > 0.5 ? 3 : 2,
        color: i % 3 === 0 ? '#ffffff' : color,
      });
    }
  }

  function spawnKoBeam(x, y, color) {
    const cx = Math.max(0, Math.min(AW, x));
    const cy = Math.max(0, Math.min(AH, y));
    koBeams.push({ x: cx, y: cy, color, life: 22 });
    spawnHitSparks(cx, cy, color, 26);
    shakeMag = 10;
    hitstopFrames = 6;
    playRetroSfx('ko');
  }

  // ---- Hit Application (Classic Smash % + Knockback Scaling) ----
  function applyHit(attacker, target, baseDamage, baseKB, angleDeg, isSmash = false) {
    if (target.invulnFrames > 0 || target.stocks <= 0) return;
    if (target.shieldFrames > 0) {
      // Blocked! Small pushback & spark
      spawnHitSparks(target.x, target.y - 4, target.slot_color, 6);
      target.vx += (target.x >= attacker.x ? 2.2 : -2.2);
      playRetroSfx('hit');
      return;
    }

    const starMult = attacker.starFrames > 0 ? 1.45 : 1.0;
    const dmg = Math.round(baseDamage * starMult);
    target.pct = Math.min(999, target.pct + dmg);
    target.lastHitBy = attacker.client_id;
    target.lastHitTick = tickCount;
    target.flashFrames = 5;
    target.respawnPlatformFrames = 0;

    // Smash formula: higher % = dramatically higher knockback
    const kb = (baseKB * starMult) * (1 + (target.pct / 82) * 1.45);
    const dir = target.x >= attacker.x ? 1 : -1;
    const rad = (angleDeg * Math.PI) / 180;
    target.vx = Math.cos(rad) * kb * dir;
    target.vy = -Math.sin(rad) * kb;
    target.grounded = false;
    target.hitstunFrames = Math.min(34, Math.floor(7 + kb * 1.4));

    hitstopFrames = isSmash || target.pct >= 80 ? 4 : 2;
    shakeMag = Math.max(shakeMag, isSmash ? 6 : 3);
    spawnHitSparks((attacker.x + target.x) / 2, (attacker.y + target.y) / 2 - 4, attacker.slot_color, isSmash ? 14 : 8);
    playRetroSfx(isSmash ? 'smash' : 'hit');
    target.justHitRumble = true;
  }

  // ---- Combat Actions ----
  function triggerAttack(f, inp) {
    if (f.attackCooldown > 0 || f.hitstunFrames > 0 || f.shieldFrames > 0) return;
    f.attackFrames = 9;
    f.attackCooldown = 14;
    f.attackType = inp.up ? 'up' : (!f.grounded ? 'air' : (Math.abs(f.vx) > 2.0 ? 'smash' : 'jab'));
    f.attackHasHit = false;
    f.respawnPlatformFrames = 0;
  }

  function triggerSpecial(f, inp) {
    if (f.specialCooldown > 0 || f.hitstunFrames > 0) return;
    const move = (f.config && f.config.special_move) || 'fireball';
    f.specialCooldown = 58; // ~1.9s cooldown
    f.attackFrames = 12;
    f.respawnPlatformFrames = 0;
    playRetroSfx('special');

    if (move === 'fireball') {
      projectiles.push({
        ownerId: f.client_id,
        color: f.slot_color,
        x: f.x + f.facing * 16,
        y: f.y - 4,
        vx: f.facing * 6.4,
        vy: 0,
        radius: 7,
        damage: 13,
        kb: 5.2,
        life: 62,
      });
    } else if (move === 'uppercut_dash') {
      f.vx = f.facing * 4.2;
      f.vy = -9.2;
      f.grounded = false;
      f.uppercutFrames = 14;
      f.jumpsLeft = Math.max(0, f.jumpsLeft - 1);
      spawnHitSparks(f.x, f.y + 8, '#facc15', 10);
    } else if (move === 'ground_slam') {
      f.vy = 9.5;
      f.vx *= 0.25;
      f.slamming = true;
      spawnHitSparks(f.x, f.y - 10, f.slot_color, 8);
    } else if (move === 'sonic_wave') {
      f.sonicWaveFrames = 12;
      for (const other of fighters) {
        if (other.client_id === f.client_id || other.stocks <= 0) continue;
        const dx = other.x - f.x;
        const dy = other.y - f.y;
        if (Math.hypot(dx, dy) < 68) {
          applyHit(f, other, 12, 6.2, 42, true);
        }
      }
      spawnHitSparks(f.x, f.y, '#00f5d4', 14);
    }
  }

  function triggerShield(f) {
    if (f.shieldCooldown > 0 || f.hitstunFrames > 0) return;
    f.shieldFrames = 14;
    f.shieldCooldown = 46;
    f.vx = f.facing * 4.0;
  }

  // ---- CPU Bot AI ----
  function computeBotInput(bot, stageDef) {
    const inp = { left: false, right: false, up: false, down: false, jump: false, attack: false, special: false, shield: false };

    // 1. Recovery priority if off main stage
    const mainPlat = stageDef.platforms[0];
    const safeLeft = mainPlat.x + 12;
    const safeRight = stageDef.platforms.reduce((mx, p) => Math.max(mx, p.solid ? p.x + p.w : 0), mainPlat.x + mainPlat.w) - 12;
    const centerX = AW / 2;

    if (bot.x < safeLeft - 8 || bot.x > safeRight + 8 || bot.y > 218) {
      inp.left = bot.x > centerX;
      inp.right = bot.x < centerX;
      if (bot.vy > 0.5 || bot.y > 196) {
        if (bot.jumpsLeft > 0) {
          inp.jump = true;
        } else if (bot.specialCooldown <= 0 && bot.config && bot.config.special_move === 'uppercut_dash') {
          inp.special = true;
        }
      }
      return inp;
    }

    // 2. Pick nearest living opponent
    let target = null;
    let bestDist = Infinity;
    for (const other of fighters) {
      if (other.client_id === bot.client_id || other.stocks <= 0) continue;
      const d = Math.hypot(other.x - bot.x, other.y - bot.y);
      if (d < bestDist) {
        bestDist = d;
        target = other;
      }
    }

    // Chase smash star if close!
    if (smashStar && Math.hypot(smashStar.x - bot.x, smashStar.y - bot.y) < 110) {
      target = { x: smashStar.x, y: smashStar.y, isStar: true };
      bestDist = Math.hypot(smashStar.x - bot.x, smashStar.y - bot.y);
    }

    if (!target) return inp;

    const dx = target.x - bot.x;
    const dy = target.y - bot.y;

    if (Math.abs(dx) > 22) {
      inp.left = dx < 0;
      inp.right = dx > 0;
    }
    if (dy < -28 && bot.grounded && Math.random() < 0.14) {
      inp.jump = true;
    }
    if (dy > 38 && bot.grounded && Math.random() < 0.08) {
      inp.down = true;
    }

    if (!target.isStar) {
      if (bestDist < 36 && Math.random() < 0.24) {
        inp.attack = true;
        inp.up = dy < -12;
      } else if (bestDist > 55 && bestDist < 180 && bot.specialCooldown <= 0 && Math.random() < 0.05) {
        inp.special = true;
      } else if (bestDist < 42 && bot.shieldCooldown <= 0 && Math.random() < 0.03) {
        inp.shield = true;
      }
    }
    return inp;
  }

  const TAUNT_DEFAULTS = ['MY JAM!', 'TOO SLOW!', 'GET REKT!', 'EZ CLAP!', 'BASS DROP!', 'NO WAY!', "LET'S GO!", 'NEXT TRACK!'];

  function showAnnouncer(text, sub = '', color = '#facc15', life = 44) {
    announcerBanner = { text, sub, color, life, maxLife: life };
  }

  // ---- Start Match From Arena State ----
  function startLocalMatch(state) {
    activeMatchId = state.match_id;
    running = true;
    matchEnded = false;
    matchEndCountdown = 0;
    countdownFrames = 90; // 3-2-1-FIGHT! (3s at 30fps)
    announcerBanner = null;
    matchTimerSec = MATCH_DURATION_SEC;
    tickCount = 0;
    hitstopFrames = 0;
    shakeMag = 0;
    projectiles = [];
    particles = [];
    koBeams = [];
    smashStar = null;
    nextStarTick = 320;

    const stageDef = STAGE_DEFS[state.stage] || STAGE_DEFS.battlefield;
    const seats = state.seats || [];
    fighters = seats.map((s, i) => {
      const sp = stageDef.spawns[i % stageDef.spawns.length];
      return {
        slot: s.slot,
        slot_color: s.slot_color || '#00f5d4',
        client_id: s.client_id,
        is_bot: !!s.is_bot,
        fighter_name: s.fighter_name || `P${i + 1}`,
        head_mode: s.head_mode || 'manual',
        config: s.config || {},
        photo_head_b64: s.photo_head_b64 || '',
        x: sp.x,
        y: sp.y,
        vx: 0,
        vy: 0,
        facing: i % 2 === 0 ? 1 : -1,
        grounded: false,
        jumpsLeft: 2,
        coyoteFrames: 0,
        jumpBufferFrames: 0,
        prevJumpHeld: false,
        prevAttackHeld: false,
        prevSpecialHeld: false,
        prevShieldHeld: false,
        dropThroughFrames: 0,
        pct: 0,
        stocks: state.stocks || 3,
        kos: 0,
        deaths: 0,
        eliminatedOrder: 0,
        lastHitBy: null,
        lastHitTick: -999,
        invulnFrames: 45,
        respawnPlatformFrames: 0,
        hitstunFrames: 0,
        flashFrames: 0,
        attackFrames: 0,
        attackCooldown: 0,
        attackType: 'jab',
        attackHasHit: false,
        specialCooldown: 0,
        uppercutFrames: 0,
        slamming: false,
        sonicWaveFrames: 0,
        shieldFrames: 0,
        shieldCooldown: 0,
        starFrames: 0,
        justHitRumble: false,
        lastKoTick: -999,
        koStreak: 0,
        tauntText: '',
        tauntFrames: 0,
      };
    });

    // Preload any selfie head images
    fighters.forEach(f => {
      if (f.photo_head_b64) getCachedPhotoImg(f.photo_head_b64);
    });

    renderHudStrip();
  }

  function stepSimulation() {
    if (!running || !arenaServerState) return;
    const stageDef = STAGE_DEFS[arenaServerState.stage] || STAGE_DEFS.battlefield;

    // Update moving platforms (Arcade Rooftop)
    for (const p of stageDef.platforms) {
      if (p.moving) {
        const bassBoost = typeof smoothBass === 'number' ? smoothBass * 8 : 0;
        p.y = p.baseY + Math.sin(tickCount * 0.05) * (16 + bassBoost);
      }
    }

    if (hitstopFrames > 0) {
      hitstopFrames--;
      return;
    }

    tickCount++;
    if (shakeMag > 0) shakeMag = Math.max(0, shakeMag - 0.8);
    if (announcerBanner) {
      announcerBanner.life--;
      if (announcerBanner.life <= 0) announcerBanner = null;
    }

    // Pre-match 3 - 2 - 1 - FIGHT! Countdown
    if (countdownFrames > 0) {
      if (countdownFrames === 90 || countdownFrames === 60 || countdownFrames === 30) {
        playRetroSfx('beep');
      }
      countdownFrames--;
      if (countdownFrames === 0) {
        playRetroSfx('go');
        showAnnouncer('FIGHT!', 'KNOCK THEM OFF THE STAGE!', '#00f5d4', 34);
      }
      return;
    }

    // Match countdown timer
    if (!matchEnded && tickCount % 30 === 0) {
      matchTimerSec = Math.max(0, matchTimerSec - 1);
      const timerEl = document.getElementById('arenaMatchTimer');
      if (timerEl) {
        const m = Math.floor(matchTimerSec / 60);
        const s = matchTimerSec % 60;
        timerEl.textContent = `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
      }
      if (matchTimerSec === 0) {
        concludeMatch();
      }
    }

    // Beat-Drop Smash Star spawner
    if (!matchEnded && !smashStar && tickCount >= nextStarTick) {
      const bassNow = typeof smoothBass === 'number' ? smoothBass : 0.2;
      if (bassNow > 0.16 || tickCount >= nextStarTick + 90) {
        const plat = stageDef.platforms[Math.floor(Math.random() * stageDef.platforms.length)];
        smashStar = {
          x: plat.x + 20 + Math.random() * Math.max(10, plat.w - 40),
          y: plat.y - 14,
          life: 270,
        };
        nextStarTick = tickCount + 480;
      }
    }
    if (smashStar) {
      smashStar.life--;
      if (smashStar.life <= 0) smashStar = null;
    }

    // Step each fighter
    for (const f of fighters) {
      if (f.stocks <= 0) continue;

      if (f.invulnFrames > 0) f.invulnFrames--;
      if (f.respawnPlatformFrames > 0) f.respawnPlatformFrames--;
      if (f.hitstunFrames > 0) f.hitstunFrames--;
      if (f.flashFrames > 0) f.flashFrames--;
      if (f.attackFrames > 0) f.attackFrames--;
      if (f.attackCooldown > 0) f.attackCooldown--;
      if (f.specialCooldown > 0) f.specialCooldown--;
      if (f.uppercutFrames > 0) f.uppercutFrames--;
      if (f.sonicWaveFrames > 0) f.sonicWaveFrames--;
      if (f.shieldFrames > 0) f.shieldFrames--;
      if (f.shieldCooldown > 0) f.shieldCooldown--;
      if (f.starFrames > 0) f.starFrames--;
      if (f.dropThroughFrames > 0) f.dropThroughFrames--;
      if (f.tauntFrames > 0) f.tauntFrames--;

      const inp = f.is_bot
        ? computeBotInput(f, stageDef)
        : (inputMap[f.client_id] || {});

      const jumpPressed = !!inp.jump && !f.prevJumpHeld;
      const attackPressed = !!inp.attack && !f.prevAttackHeld;
      const specialPressed = !!inp.special && !f.prevSpecialHeld;
      const shieldPressed = !!inp.shield && !f.prevShieldHeld;
      f.prevJumpHeld = !!inp.jump;
      f.prevAttackHeld = !!inp.attack;
      f.prevSpecialHeld = !!inp.special;
      f.prevShieldHeld = !!inp.shield;

      if (jumpPressed) f.jumpBufferFrames = 5;
      else if (f.jumpBufferFrames > 0) f.jumpBufferFrames--;

      if (f.grounded) f.coyoteFrames = 4;
      else if (f.coyoteFrames > 0) f.coyoteFrames--;

      // Respawn platform hover until player moves or timer expires
      if (f.respawnPlatformFrames > 0 && (inp.left || inp.right || inp.jump || inp.attack || inp.special)) {
        f.respawnPlatformFrames = 0;
      }

      if (f.respawnPlatformFrames === 0 && f.hitstunFrames === 0 && f.shieldFrames === 0) {
        // Horizontal movement
        const accel = f.grounded ? MOVE_ACCEL : AIR_ACCEL;
        if (inp.left && !inp.right) {
          f.vx = Math.max(-MAX_RUN, f.vx - accel);
          f.facing = -1;
        } else if (inp.right && !inp.left) {
          f.vx = Math.min(MAX_RUN, f.vx + accel);
          f.facing = 1;
        } else if (f.grounded) {
          f.vx *= FRICTION;
          if (Math.abs(f.vx) < 0.1) f.vx = 0;
        } else {
          f.vx *= 0.96;
        }

        // Drop through pass-through platforms
        if (inp.down && f.grounded) {
          f.dropThroughFrames = 8;
        } else if (inp.down && !f.grounded && f.vy > 0) {
          f.vy = Math.min(MAX_FALL, f.vy + 0.55); // fast fall
        }

        // Jump (with coyote time + double jump)
        if (f.jumpBufferFrames > 0) {
          if (f.coyoteFrames > 0) {
            f.vy = JUMP_VEL;
            f.grounded = false;
            f.coyoteFrames = 0;
            f.jumpBufferFrames = 0;
            f.jumpsLeft = 1;
            playRetroSfx('jump');
          } else if (f.jumpsLeft > 0) {
            f.vy = DOUBLE_JUMP_VEL;
            f.jumpsLeft--;
            f.jumpBufferFrames = 0;
            spawnHitSparks(f.x, f.y + 14, '#ffffff', 5);
            playRetroSfx('jump');
          }
        }

        if (attackPressed) triggerAttack(f, inp);
        if (specialPressed) triggerSpecial(f, inp);
        if (shieldPressed) triggerShield(f);
      } else if (f.shieldFrames > 0) {
        f.vx *= 0.88;
      } else if (f.hitstunFrames > 0) {
        f.vx *= 0.985;
        if (f.pct >= 70 && tickCount % 2 === 0) {
          particles.push({
            x: f.x, y: f.y, vx: (Math.random() - 0.5) * 0.8, vy: -0.4,
            life: 10, size: 3, color: '#cbd5e1',
          });
        }
      }

      // Gravity & Integration
      const prevY = f.y;
      if (f.respawnPlatformFrames > 0) {
        f.vx = 0;
        f.vy = 0;
      } else {
        f.vy = Math.min(MAX_FALL, f.vy + GRAVITY);
        f.x += f.vx;
        f.y += f.vy;
      }

      // Platform Collisions (feet at f.y + 16)
      f.grounded = false;
      const feetPrev = prevY + 16;
      const feetNow = f.y + 16;
      if (f.vy >= 0) {
        for (const p of stageDef.platforms) {
          if (!p.solid && f.dropThroughFrames > 0) continue;
          if (f.x + 8 >= p.x && f.x - 8 <= p.x + p.w) {
            if (feetPrev <= p.y + 6 && feetNow >= p.y) {
              f.y = p.y - 16;
              f.vy = 0;
              f.grounded = true;
              f.jumpsLeft = 2;
              if (f.slamming) {
                f.slamming = false;
                shakeMag = Math.max(shakeMag, 6);
                spawnHitSparks(f.x, p.y, f.slot_color, 16);
                playRetroSfx('smash');
                for (const other of fighters) {
                  if (other.client_id === f.client_id || other.stocks <= 0) continue;
                  if (Math.hypot(other.x - f.x, other.y - f.y) < 58) {
                    applyHit(f, other, 16, 6.4, 58, true);
                  }
                }
              }
              break;
            }
          }
        }
      }

      // Active Melee Hitboxes
      if (f.attackFrames > 2 && f.attackFrames < 8 && !f.attackHasHit) {
        const reachX = f.x + f.facing * (f.attackType === 'up' ? 8 : 22);
        const reachY = f.attackType === 'up' ? (f.y - 18) : (f.y - 2);
        const hitRad = f.attackType === 'smash' ? 24 : 21;
        for (const other of fighters) {
          if (other.client_id === f.client_id || other.stocks <= 0) continue;
          if (Math.hypot(other.x - reachX, other.y - reachY) < hitRad) {
            f.attackHasHit = true;
            if (f.attackType === 'up') {
              applyHit(f, other, 11, 5.4, 75, true);
            } else if (f.attackType === 'smash') {
              applyHit(f, other, 13, 6.2, 30, true);
            } else if (f.attackType === 'air') {
              applyHit(f, other, 10, 4.9, 38, false);
            } else {
              applyHit(f, other, 8, 3.8, 36, false);
            }
            break;
          }
        }
      }

      // Uppercut Dash active hitbox
      if (f.uppercutFrames > 4) {
        for (const other of fighters) {
          if (other.client_id === f.client_id || other.stocks <= 0) continue;
          if (Math.hypot(other.x - f.x, other.y - f.y) < 25) {
            f.uppercutFrames = 0;
            applyHit(f, other, 15, 6.4, 72, true);
            break;
          }
        }
      }

      // Collect Beat-Drop Smash Star
      if (smashStar && Math.hypot(smashStar.x - f.x, smashStar.y - f.y) < 22) {
        f.starFrames = 190; // ~6.3 seconds of super power
        spawnHitSparks(smashStar.x, smashStar.y, '#facc15', 18);
        playRetroSfx('special');
        showAnnouncer('SMASH STAR!', `${f.fighter_name} POWERED UP!`, '#facc15', 38);
        smashStar = null;
      }

      // Blast-Zone Ring-Out Check!
      if (f.x < -50 || f.x > AW + 50 || f.y < -65 || f.y > AH + 48) {
        spawnKoBeam(f.x, f.y, f.slot_color);
        f.stocks = Math.max(0, f.stocks - 1);
        f.deaths++;
        f.justHitRumble = true;

        // Credit KO to last attacker within 7 seconds + Trigger Arcade Announcer
        if (f.lastHitBy && (tickCount - f.lastHitTick) < 210) {
          const killer = fighters.find(k => k.client_id === f.lastHitBy);
          if (killer) {
            killer.kos++;
            if (tickCount - killer.lastKoTick < 140) {
              killer.koStreak = (killer.koStreak || 1) + 1;
            } else {
              killer.koStreak = 1;
            }
            killer.lastKoTick = tickCount;
            const koLabel = killer.koStreak >= 3 ? 'TRIPLE KO!' : (killer.koStreak === 2 ? 'DOUBLE KO!' : (killer.kos >= 4 ? 'UNSTOPPABLE!' : 'KO!'));
            showAnnouncer(koLabel, `${killer.fighter_name} LAUNCHED ${f.fighter_name}!`, killer.slot_color, 44);
            if (killer.is_bot && Math.random() < 0.65) {
              killer.tauntText = TAUNT_DEFAULTS[Math.floor(Math.random() * TAUNT_DEFAULTS.length)];
              killer.tauntFrames = 55;
            }
          }
        } else {
          showAnnouncer('RING OUT!', `${f.fighter_name} FELL OFF!`, '#ff2a85', 36);
        }

        if (f.stocks > 0) {
          f.x = AW / 2 + (f.slot - 1.5) * 32;
          f.y = 58;
          f.vx = 0;
          f.vy = 0;
          f.pct = 0;
          f.hitstunFrames = 0;
          f.slamming = false;
          f.invulnFrames = 65;
          f.respawnPlatformFrames = 55;
        } else {
          f.eliminatedOrder = tickCount;
        }
      }
    }

    // Update Projectiles
    for (let i = projectiles.length - 1; i >= 0; i--) {
      const pr = projectiles[i];
      pr.x += pr.vx;
      pr.y += pr.vy;
      pr.life--;
      let hit = false;
      for (const other of fighters) {
        if (other.client_id === pr.ownerId || other.stocks <= 0) continue;
        if (Math.hypot(other.x - pr.x, other.y - pr.y) < pr.radius + 14) {
          const owner = fighters.find(k => k.client_id === pr.ownerId) || { client_id: pr.ownerId, slot_color: pr.color, starFrames: 0, x: pr.x, y: pr.y };
          applyHit(owner, other, pr.damage, pr.kb, 35, true);
          hit = true;
          break;
        }
      }
      if (hit || pr.life <= 0 || pr.x < -30 || pr.x > AW + 30) {
        projectiles.splice(i, 1);
      }
    }

    // Update Particles & KO Beams
    for (let i = particles.length - 1; i >= 0; i--) {
      const pt = particles[i];
      pt.x += pt.vx;
      pt.y += pt.vy;
      pt.vy += 0.12;
      pt.life--;
      if (pt.life <= 0) particles.splice(i, 1);
    }
    for (let i = koBeams.length - 1; i >= 0; i--) {
      koBeams[i].life--;
      if (koBeams[i].life <= 0) koBeams.splice(i, 1);
    }

    // Check Last-Fighter-Standing Win Condition
    if (!matchEnded) {
      const alive = fighters.filter(f => f.stocks > 0);
      if (alive.length <= 1 && fighters.length >= 2) {
        concludeMatch();
      }
    } else if (matchEndCountdown > 0) {
      matchEndCountdown--;
    }

    // Push lightweight HUD snapshot to active phone controllers (~4Hz)
    const nowMs = performance.now();
    if (nowMs - lastHudSyncTs > 240) {
      lastHudSyncTs = nowMs;
      renderHudStrip();
      pushMobileHudSnapshot();
    }
  }

  function concludeMatch() {
    if (matchEnded) return;
    matchEnded = true;
    matchEndCountdown = 36;
    playRetroSfx('win');

    const sorted = [...fighters].sort((a, b) => {
      if (b.stocks !== a.stocks) return b.stocks - a.stocks;
      if (b.kos !== a.kos) return b.kos - a.kos;
      if (a.stocks > 0 && b.stocks > 0) return a.pct - b.pct;
      return b.eliminatedOrder - a.eliminatedOrder;
    });

    const winner = sorted[0] || null;
    const rankings = sorted.map((f, idx) => ({
      rank: idx + 1,
      client_id: f.client_id,
      fighter_name: f.fighter_name,
      is_bot: f.is_bot,
      slot_color: f.slot_color,
      stocks: f.stocks,
      kos: f.kos,
      pct: f.pct,
    }));

    setTimeout(() => {
      if (typeof ws !== 'undefined' && ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({
          type: 'arena_match_end',
          match_id: activeMatchId,
          winner_client_id: winner ? winner.client_id : null,
          rankings: rankings,
        }));
      }
    }, 1000);
  }

  function pushMobileHudSnapshot() {
    if (typeof ws === 'undefined' || !ws || ws.readyState !== WebSocket.OPEN) return;
    const hudFighters = fighters.map(f => {
      const rumble = !!f.justHitRumble;
      f.justHitRumble = false;
      return {
        client_id: f.client_id,
        fighter_name: f.fighter_name,
        slot: f.slot,
        slot_color: f.slot_color,
        pct: f.pct,
        stocks: f.stocks,
        kos: f.kos,
        special_ready: f.specialCooldown <= 0,
        special_pct: Math.max(0, Math.min(100, Math.round(((58 - f.specialCooldown) / 58) * 100))),
        rumble: rumble,
      };
    });
    ws.send(JSON.stringify({
      type: 'arena_hud',
      match_id: activeMatchId,
      timer: matchTimerSec,
      fighters: hudFighters,
    }));
  }

  // ---- Arena Canvas Renderer ----
  function renderArenaCanvas() {
    if (!ctx) return;
    const pal = getStagePalette();
    const stageId = (arenaServerState && arenaServerState.stage) || 'battlefield';
    const stageDef = STAGE_DEFS[stageId] || STAGE_DEFS.battlefield;
    const bassNow = typeof smoothBass === 'number' ? smoothBass : 0.15;

    ctx.save();
    if (shakeMag > 0.5) {
      ctx.translate((Math.random() - 0.5) * shakeMag, (Math.random() - 0.5) * shakeMag);
    }

    // 1. Retro Sky Backdrop + Starfield
    const grad = ctx.createLinearGradient(0, 0, 0, AH);
    grad.addColorStop(0, pal.bg_primary);
    grad.addColorStop(1, pal.bg_secondary);
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, AW, AH);

    // Synth Horizon Sun / Beat Ring
    const sunR = 38 + Math.round(bassNow * 14);
    ctx.fillStyle = pal.pixel_highlight;
    ctx.globalAlpha = 0.24;
    ctx.beginPath();
    ctx.arc(AW / 2, 130, sunR, 0, Math.PI * 2);
    ctx.fill();
    ctx.globalAlpha = 1.0;

    // Perspective Grid Lines at bottom
    ctx.strokeStyle = pal.accent_neon;
    ctx.globalAlpha = 0.16;
    ctx.lineWidth = 1;
    for (let y = 180; y < AH; y += 16) {
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(AW, y);
      ctx.stroke();
    }
    ctx.globalAlpha = 1.0;

    // 2. Stage Platforms
    for (const p of stageDef.platforms) {
      if (p.solid) {
        // Thick neon main stage deck with underside thrusters
        ctx.fillStyle = '#090518';
        ctx.fillRect(p.x, p.y, p.w, p.h + 10);
        ctx.fillStyle = pal.bg_secondary;
        ctx.fillRect(p.x + 2, p.y + 4, p.w - 4, p.h);
        ctx.fillStyle = pal.accent_neon;
        ctx.fillRect(p.x, p.y, p.w, 4);
        // Beat-pulsing stage trim blocks
        ctx.fillStyle = pal.pixel_highlight;
        for (let bx = p.x + 12; bx < p.x + p.w - 14; bx += 28) {
          ctx.fillRect(bx, p.y + 8, 12, 4);
        }
      } else {
        // Floating pass-through neon platform
        ctx.fillStyle = '#0b0718';
        ctx.fillRect(p.x - 1, p.y - 1, p.w + 2, p.h + 2);
        ctx.fillStyle = pal.pixel_highlight;
        ctx.fillRect(p.x, p.y, p.w, 3);
        ctx.fillStyle = pal.accent_neon;
        ctx.fillRect(p.x + 4, p.y + 3, p.w - 8, p.h - 3);
      }
    }

    // 3. Beat-Drop Smash Star Item
    if (smashStar) {
      const pulse = Math.sin(tickCount * 0.35) * 3;
      const sx = Math.round(smashStar.x);
      const sy = Math.round(smashStar.y + pulse);
      ctx.fillStyle = '#facc15';
      ctx.fillRect(sx - 5, sy - 5, 10, 10);
      ctx.fillStyle = '#ffffff';
      ctx.fillRect(sx - 2, sy - 8, 4, 16);
      ctx.fillRect(sx - 8, sy - 2, 16, 4);
    }

    // 4. Fighters
    for (const f of fighters) {
      if (f.sonicWaveFrames > 0) {
        const rad = (12 - f.sonicWaveFrames) * 6 + 14;
        ctx.strokeStyle = f.slot_color;
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.arc(f.x, f.y, rad, 0, Math.PI * 2);
        ctx.stroke();
      }
      drawFighterCharacter(f);
    }

    // 5. Projectiles
    for (const pr of projectiles) {
      ctx.fillStyle = pr.color;
      ctx.beginPath();
      ctx.arc(pr.x, pr.y, pr.radius, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = '#ffffff';
      ctx.fillRect(pr.x - 2, pr.y - 2, 4, 4);
    }

    // 6. Particles
    for (const pt of particles) {
      ctx.fillStyle = pt.color;
      ctx.fillRect(Math.round(pt.x), Math.round(pt.y), pt.size, pt.size);
    }

    // 7. KO Blast Beams
    for (const kb of koBeams) {
      const alpha = kb.life / 22;
      ctx.save();
      ctx.globalAlpha = alpha;
      ctx.strokeStyle = kb.color;
      ctx.lineWidth = 14 * alpha;
      ctx.beginPath();
      ctx.moveTo(kb.x, kb.y);
      ctx.lineTo(AW / 2, AH / 2);
      ctx.stroke();
      ctx.strokeStyle = '#ffffff';
      ctx.lineWidth = 5 * alpha;
      ctx.stroke();
      ctx.restore();
    }

    // 8. Pre-Match 3-2-1 Countdown & Arcade KO Announcer Banner
    if (countdownFrames > 0) {
      const num = Math.ceil(countdownFrames / 30);
      ctx.save();
      ctx.fillStyle = 'rgba(0, 0, 0, 0.45)';
      ctx.fillRect(0, AH / 2 - 36, AW, 72);
      ctx.font = '34px "Press Start 2P", monospace';
      ctx.textAlign = 'center';
      ctx.fillStyle = '#000000';
      ctx.fillText(String(num), AW / 2 + 3, AH / 2 + 15);
      ctx.fillStyle = num === 1 ? '#ff2a85' : (num === 2 ? '#facc15' : '#00f5d4');
      ctx.fillText(String(num), AW / 2, AH / 2 + 12);
      ctx.font = '8px "Press Start 2P", monospace';
      ctx.fillStyle = '#ffffff';
      ctx.fillText('GET READY TO SMASH!', AW / 2, AH / 2 - 20);
      ctx.restore();
    } else if (announcerBanner) {
      ctx.save();
      const alpha = Math.min(1, announcerBanner.life / 10);
      ctx.globalAlpha = alpha;
      ctx.fillStyle = 'rgba(9, 5, 24, 0.78)';
      ctx.fillRect(40, 26, AW - 80, 40);
      ctx.strokeStyle = announcerBanner.color;
      ctx.lineWidth = 2;
      ctx.strokeRect(40, 26, AW - 80, 40);
      ctx.font = '16px "Press Start 2P", monospace';
      ctx.textAlign = 'center';
      ctx.fillStyle = '#000000';
      ctx.fillText(announcerBanner.text, AW / 2 + 2, 48);
      ctx.fillStyle = announcerBanner.color;
      ctx.fillText(announcerBanner.text, AW / 2, 46);
      if (announcerBanner.sub) {
        ctx.font = '7px "Press Start 2P", monospace';
        ctx.fillStyle = '#ffffff';
        ctx.fillText(announcerBanner.sub.slice(0, 42), AW / 2, 60);
      }
      ctx.restore();
    }

    ctx.restore();
  }

  // ---- HUD Strip & Lobby/Results Overlays ----
  function renderHudStrip() {
    const strip = document.getElementById('arenaHudStrip');
    if (!strip) return;
    const list = fighters.length > 0 ? fighters : ((arenaServerState && arenaServerState.seats) || []);
    if (list.length === 0) {
      strip.innerHTML = `<div class="col-span-full text-center text-[9px] text-gray-400 py-1">JOIN FROM [BRAWL] ON YOUR PHONE</div>`;
      return;
    }

    strip.innerHTML = list.map((f, idx) => {
      const pct = typeof f.pct === 'number' ? f.pct : 0;
      const stocks = typeof f.stocks === 'number' ? f.stocks : (arenaServerState ? arenaServerState.stocks : 3);
      const pctColor = pct >= 110 ? 'text-red-500' : (pct >= 65 ? 'text-amber-400' : 'text-white');
      const stockDots = Array.from({ length: Math.max(0, stocks) })
        .map(() => `<span class="inline-block w-2.5 h-2.5 border border-white" style="background:${f.slot_color || '#00f5d4'}"></span>`)
        .join('');
      return `
        <div class="px-2.5 py-1.5 bg-[#0e0824] border-2 flex items-center justify-between gap-2 min-w-0 ${stocks <= 0 ? 'opacity-40' : ''}" style="border-color:${f.slot_color || '#00f5d4'}">
          <div class="min-w-0 flex-1">
            <div class="text-[8px] xl:text-[9px] truncate" style="color:${f.slot_color || '#00f5d4'}">
              ${f.is_bot ? 'CPU' : 'P' + (idx + 1)} ${escHtml(f.fighter_name)}
            </div>
            <div class="flex items-center gap-1 mt-1">${stockDots || '<span class="text-[7px] text-red-500">KO!</span>'}</div>
          </div>
          <div class="text-sm xl:text-base font-bold ${pctColor} shrink-0">
            ${pct}%
          </div>
        </div>
      `;
    }).join('');
  }

  function renderLobbyOverlay(state) {
    const slotsEl = document.getElementById('arenaLobbySlots');
    if (!slotsEl) return;
    const seats = state.seats || [];
    const cards = [];
    for (let i = 0; i < 4; i++) {
      const s = seats[i];
      if (s) {
        const avatarThumb = (s.head_mode === 'photo_head' && s.photo_head_b64)
          ? `<img src="${s.photo_head_b64}" class="w-10 h-10 mx-auto mb-1.5 border-2 border-white" style="image-rendering:pixelated;" />`
          : `<div class="w-10 h-10 mx-auto mb-1.5 border-2 border-white flex items-center justify-center text-xs" style="background:${(s.config && s.config.primary_color) || '#ff2a85'};color:#fff;">${s.is_bot ? 'BOT' : 'P' + (i + 1)}</div>`;
        cards.push(`
          <div class="p-2.5 bg-black/90 border-2 text-center" style="border-color:${s.slot_color}">
            ${avatarThumb}
            <div class="text-[8px] text-white truncate">${escHtml(s.fighter_name)}</div>
            <div class="text-[7px] mt-0.5" style="color:${s.slot_color}">${s.is_bot ? 'CPU BOT' : 'READY!'}</div>
          </div>
        `);
      } else {
        cards.push(`
          <div class="p-2.5 bg-black/50 border-2 border-dashed border-gray-700 flex flex-col items-center justify-center min-h-[86px]">
            <div class="text-[8px] text-gray-500">SLOT ${i + 1}</div>
            <div class="text-[7px] text-gray-600 mt-1">OPEN</div>
          </div>
        `);
      }
    }
    slotsEl.innerHTML = cards.join('');
  }

  function renderResultsOverlay(state) {
    const res = state.results || {};
    const rankings = res.rankings || [];
    const winner = rankings[0];
    const banner = document.getElementById('arenaWinnerBanner');
    if (banner) {
      banner.textContent = winner ? `${winner.fighter_name} WINS!` : 'MATCH COMPLETE!';
    }
    const listEl = document.getElementById('arenaResultsList');
    if (listEl) {
      const medals = ['1ST', '2ND', '3RD', '4TH'];
      listEl.innerHTML = rankings.map((r, i) => `
        <div class="p-2.5 bg-black/90 border-2 text-center" style="border-color:${r.slot_color || '#00f5d4'}">
          <div class="text-[9px] text-amber-300 mb-1">${medals[i] || '#' + (i + 1)}</div>
          <div class="text-[9px] text-white truncate mb-1">${escHtml(r.fighter_name)}</div>
          <div class="text-[8px] text-[#00f5d4]">KOs: ${r.kos || 0}</div>
        </div>
      `).join('');
    }
  }

  // ---- Public Hooks Called By bigscreen-app.js ----
  window.syncArenaState = function (state) {
    arenaServerState = state;
    const lobbyOv = document.getElementById('arenaLobbyOverlay');
    const resultsOv = document.getElementById('arenaResultsOverlay');
    const stageLbl = document.getElementById('arenaStageLabel');
    const timerEl = document.getElementById('arenaMatchTimer');

    if (!state || state.status === 'idle') {
      running = false;
      fighters = [];
      if (lobbyOv) lobbyOv.classList.add('hidden');
      if (resultsOv) resultsOv.classList.add('hidden');
      return;
    }

    const stDef = STAGE_DEFS[state.stage] || STAGE_DEFS.battlefield;
    if (stageLbl) stageLbl.textContent = stDef.name;

    if (state.status === 'lobby') {
      running = false;
      fighters = [];
      if (timerEl) timerEl.textContent = `LOBBY (${(state.seats || []).length}/4)`;
      if (lobbyOv) lobbyOv.classList.remove('hidden');
      if (resultsOv) resultsOv.classList.add('hidden');
      renderLobbyOverlay(state);
      renderHudStrip();
    } else if (state.status === 'playing') {
      if (lobbyOv) lobbyOv.classList.add('hidden');
      if (resultsOv) resultsOv.classList.add('hidden');
      if (!running || activeMatchId !== state.match_id) {
        startLocalMatch(state);
      } else {
        // Sync if a human left mid-match and became a CPU bot
        (state.seats || []).forEach(seat => {
          const existing = fighters.find(f => f.slot === seat.slot);
          if (existing && seat.is_bot && !existing.is_bot) {
            existing.is_bot = true;
            existing.fighter_name = seat.fighter_name;
          }
        });
      }
    } else if (state.status === 'results') {
      running = false;
      if (timerEl) timerEl.textContent = 'GAME SET!';
      if (lobbyOv) lobbyOv.classList.add('hidden');
      if (resultsOv) resultsOv.classList.remove('hidden');
      renderResultsOverlay(state);
    }
  };

  window.handleArenaFighterInput = function (clientId, inp) {
    if (!clientId || !inp) return;
    inputMap[clientId] = {
      left: !!inp.left,
      right: !!inp.right,
      up: !!inp.up,
      down: !!inp.down,
      jump: !!inp.jump,
      attack: !!inp.attack,
      special: !!inp.special,
      shield: !!inp.shield,
    };
  };

  window.handleArenaFighterTaunt = function (clientId, text) {
    const f = fighters.find(k => k.client_id === clientId);
    if (!f || f.stocks <= 0) return;
    f.tauntText = (text && String(text).trim())
      ? String(text).trim().toUpperCase().slice(0, 16)
      : TAUNT_DEFAULTS[Math.floor(Math.random() * TAUNT_DEFAULTS.length)];
    f.tauntFrames = 65;
    playRetroSfx('taunt');
  };

  // Optional local keyboard fallback for Slot 0 (handy for testing directly on laptop/Pi keyboard)
  const localKeys = {};
  function syncLocalP1Input() {
    if (!running || !fighters.length || fighters[0].is_bot) return;
    const p1Id = fighters[0].client_id;
    inputMap[p1Id] = {
      left: !!localKeys['ArrowLeft'],
      right: !!localKeys['ArrowRight'],
      up: !!localKeys['ArrowUp'],
      down: !!localKeys['ArrowDown'],
      jump: !!localKeys['ArrowUp'] || !!localKeys[' '],
      attack: !!localKeys['z'] || !!localKeys['Z'],
      special: !!localKeys['x'] || !!localKeys['X'],
      shield: !!localKeys['c'] || !!localKeys['C'] || !!localKeys['Shift'],
    };
  }
  document.addEventListener('keydown', (e) => {
    if (!window.arenaModeActive || !running) return;
    if (['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', ' ', 'z', 'Z', 'x', 'X', 'c', 'C', 'Shift'].includes(e.key)) {
      localKeys[e.key] = true;
      syncLocalP1Input();
    }
  });
  document.addEventListener('keyup', (e) => {
    if (localKeys[e.key]) {
      localKeys[e.key] = false;
      syncLocalP1Input();
    }
  });

  // Main 30 FPS Arena Loop
  function arenaRafLoop(ts) {
    if (window.arenaModeActive) {
      if (!lastFrameTs || (ts - lastFrameTs) >= FRAME_MS) {
        lastFrameTs = ts;
        if (running) {
          stepSimulation();
        }
        renderArenaCanvas();
      }
    }
    requestAnimationFrame(arenaRafLoop);
  }
  requestAnimationFrame(arenaRafLoop);
})();
