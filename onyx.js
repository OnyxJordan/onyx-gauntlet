/* onyx.js - Onyx raster art for every Onyx Sports page (hub, MLB, NBA).
   onyxodds.com draws its artwork as text: shapes filled with monospace
   characters picked from a brightness ramp, drifting like a slow wave and
   rippling around the cursor (the giant ONYX in its footer). This draws the
   same thing on a canvas, so any element can carry it:

     <canvas data-ox-art="wordmark"></canvas>       the ONYX wordmark
     <canvas data-ox-art="basketball" data-ox-tone="green"></canvas>

   Shapes are vector paths (the real Onyx wordmark and logo mark included),
   rasterized once per resize into a grid with one cell per character.
   Frames run only while a canvas is on screen and the tab is visible;
   reduced-motion users get one still frame. No dependencies. */
(function () {
  'use strict';
  if (window.OnyxArt) return;

  var RAMP = ' .:-_;|!?*7=0123456789@';
  var TONES = {
    purple: [176, 56, 249], lilac: [215, 149, 255], blue: [99, 91, 255],
    green: [97, 233, 112], white: [252, 252, 252],
    // Harvest tones, added here for the Thanksgiving round. This repository
    // keeps its own copy of the engine, so these and the shapes below do not
    // exist in onyx-baseball-fix. Keep them when syncing the engine back.
    amber: [255, 168, 61], ember: [255, 122, 48], cranberry: [214, 58, 74],
    wheat: [240, 200, 128],
    // Christmas tones, same deal as the harvest ones above: this repository
    // owns its copy of the engine. Snow is cooled rather than pure white so
    // falling flakes separate from the page's own white type instead of
    // reading as stray characters.
    red: [255, 59, 78], holly: [47, 191, 107], pine: [31, 157, 85],
    gold: [245, 196, 81], snow: [223, 238, 255],
    // New Year tones. The round is dressed in the house purple rather than a
    // new accent, so this adds only what purple cannot do on its own: the
    // gold above, and a cool silver for sparks that would otherwise read as
    // the page's own white type.
    silver: [206, 212, 224]
  };
  var REDUCED = matchMedia('(prefers-reduced-motion: reduce)').matches;

  // ── shapes: each draws white on a w x h canvas ──────────────────
  var WORD = 'M28.344 0C4.264 0 0 4.076 0 23.472S4.263 46.85 28.344 46.85s28.25-4.03 28.25-23.378C56.595 4.122 52.426 0 28.345 0m12.134 25.018c0 8.948-2.108 11.01-10.447 11.01h-3.326c-8.433 0-10.495-2.015-10.495-11.01v-3.139c0-8.995 2.061-11.057 10.494-11.057h3.327c8.34 0 10.447 2.062 10.447 11.057zM217.667 45.866l-16.852-23.094L216.776.984h-18.459l-7.616 13.618L183.232.984h-34.294l-8.425 15.88-9.097-15.88h-31.39v30.332L84.378.983h-23.19v44.882h14.57V13.741l16.678 32.125h22.067V2.633l17.475 26.742v16.491h16.023V29.61l17.045-26.911 14.796 20.168-16.803 23h19.115l7.97-14.196 8.053 14.196z';
  var MARK = 'm39.041 109.178 18.493 9.863-33.972 17.945L0 124.384v-84.11l39.041-20.411zm21.918-81.37-18.493-9.863L76.438 0 100 12.603v84.246L60.959 117.26z';
  function fitPath(c, d, vw, vh, pad) {
    var s = Math.min((c.canvas.width * (1 - pad)) / vw, (c.canvas.height * (1 - pad)) / vh);
    c.save();
    c.translate((c.canvas.width - vw * s) / 2, (c.canvas.height - vh * s) / 2);
    c.scale(s, s); c.fill(new Path2D(d)); c.restore();
  }
  // circle-based balls in a unit box centred on (0,0), radius 1
  function ball(c, draw) {
    var w = c.canvas.width, h = c.canvas.height, r = Math.min(w, h) * 0.46;
    c.save(); c.translate(w / 2, h / 2); c.scale(r, r);
    c.lineCap = 'round'; c.lineJoin = 'round';
    draw(c); c.restore();
  }
  function knock(c, fn) {       // erase a filled region from the shape
    c.save(); c.globalCompositeOperation = 'destination-out'; c.beginPath(); fn(c); c.fill(); c.restore();
  }
  function cut(c, fn, lw) {     // erase strokes from the shape (seams, laces)
    c.save(); c.globalCompositeOperation = 'destination-out'; c.lineWidth = lw; c.beginPath(); fn(c); c.stroke(); c.restore();
  }
  function football(c, tilt) {
    ball(c, function (c) {
      c.rotate(tilt);
      c.beginPath(); c.moveTo(-1.02, 0);
      c.bezierCurveTo(-0.62, -0.72, 0.62, -0.72, 1.02, 0);
      c.bezierCurveTo(0.62, 0.72, -0.62, 0.72, -1.02, 0); c.fill();
      cut(c, function (c) { c.moveTo(-0.34, -0.02); c.lineTo(0.34, -0.02); }, 0.07);
      cut(c, function (c) { for (var i = -2; i <= 2; i++) { c.moveTo(i * 0.13, -0.13); c.lineTo(i * 0.13, 0.09); } }, 0.05);
      cut(c, function (c) { c.moveTo(-0.78, -0.3); c.quadraticCurveTo(-0.66, 0, -0.78, 0.3); c.moveTo(0.78, -0.3); c.quadraticCurveTo(0.66, 0, 0.78, 0.3); }, 0.05);
    });
  }
  // A card: a rounded plate, an inset frame line, and whatever emblem the
  // face knocks out of the middle.
  function cardFace(c, emblem) {
    var w = c.canvas.width, h = c.canvas.height;
    var px = w * 0.05, py = h * 0.02, r = w * 0.06;
    function plate(c, x0, y0, x1, y1, r) {
      c.moveTo(x0 + r, y0);
      c.lineTo(x1 - r, y0); c.quadraticCurveTo(x1, y0, x1, y0 + r);
      c.lineTo(x1, y1 - r); c.quadraticCurveTo(x1, y1, x1 - r, y1);
      c.lineTo(x0 + r, y1); c.quadraticCurveTo(x0, y1, x0, y1 - r);
      c.lineTo(x0, y0 + r); c.quadraticCurveTo(x0, y0, x0 + r, y0);
      c.closePath();
    }
    c.beginPath(); plate(c, px, py, w - px, h - py, r); c.fill();
    // The frame has to be about one cell wide at the size it falls at, or it
    // lands between two cells and is not drawn at all.
    cut(c, function (c) { plate(c, w * 0.21, h * 0.17, w * 0.79, h * 0.83, r * 0.7); }, w * 0.055);
    emblem(c, w, h, plate, r);
  }
  // Half an outline, right side only, top to bottom; the left is mirrored from
  // it so the shape cannot come out lopsided.
  function mirrored(c, pts) {
    c.beginPath(); c.moveTo(pts[0][0], pts[0][1]);
    for (var i = 1; i < pts.length; i++) c.lineTo(pts[i][0], pts[i][1]);
    for (var j = pts.length - 1; j >= 0; j--) c.lineTo(-pts[j][0], pts[j][1]);
    c.closePath(); c.fill();
  }
  var SHAPES = {
    // Draws nothing: for a canvas that exists only to carry falling leaves,
    // so they can sit at full opacity over a dimmed texture canvas.
    none: function () {},
    wordmark: function (c) { fitPath(c, WORD, 218, 47, 0.04); },
    mark: function (c) { fitPath(c, MARK, 100, 137, 0.1); },
    basketball: function (c) {
      ball(c, function (c) {
        c.beginPath(); c.arc(0, 0, 1, 0, 7); c.fill();
        cut(c, function (c) {
          c.moveTo(-1, 0); c.lineTo(1, 0); c.moveTo(0, -1); c.lineTo(0, 1);
          c.moveTo(-0.72, -0.7); c.quadraticCurveTo(-0.3, 0, -0.72, 0.7);
          c.moveTo(0.72, -0.7); c.quadraticCurveTo(0.3, 0, 0.72, 0.7);
        }, 0.07);
      });
    },
    baseball: function (c) {
      ball(c, function (c) {
        c.beginPath(); c.arc(0, 0, 1, 0, 7); c.fill();
        cut(c, function (c) {
          c.moveTo(-0.62, -0.78); c.bezierCurveTo(-0.22, -0.3, -0.22, 0.3, -0.62, 0.78);
          c.moveTo(0.62, -0.78); c.bezierCurveTo(0.22, -0.3, 0.22, 0.3, 0.62, 0.78);
        }, 0.06);
        cut(c, function (c) {
          for (var i = -3; i <= 3; i++) {
            var y = i * 0.2, x = -0.52 + Math.abs(i) * 0.03;
            c.moveTo(x - 0.08, y - 0.04); c.lineTo(x + 0.06, y + 0.03);
            c.moveTo(-x + 0.08, y - 0.04); c.lineTo(-x - 0.06, y + 0.03);
          }
        }, 0.035);
      });
    },
    football: function (c) { football(c, -0.5); },
    cfb: function (c) {
      football(c, 0.5);
      ball(c, function (c) {     // a star over the ball for the college game
        c.save(); c.translate(0.66, -0.66); c.scale(0.24, 0.24); c.beginPath();
        for (var i = 0; i < 10; i++) { var a = -Math.PI / 2 + i * Math.PI / 5, rr = i % 2 ? 0.45 : 1; c.lineTo(Math.cos(a) * rr, Math.sin(a) * rr); }
        c.closePath(); c.fill(); c.restore();
      });
    },
    cbb: function (c) {          // the basketball with the college star (cfb's), for college basketball
      SHAPES.basketball(c);
      ball(c, function (c) {
        c.save(); c.translate(0.72, -0.72); c.scale(0.24, 0.24); c.beginPath();
        for (var i = 0; i < 10; i++) { var a = -Math.PI / 2 + i * Math.PI / 5, rr = i % 2 ? 0.45 : 1; c.lineTo(Math.cos(a) * rr, Math.sin(a) * rr); }
        c.closePath(); c.fill(); c.restore();
      });
    },
    hockey: function (c) {
      ball(c, function (c) {
        c.save(); c.rotate(-0.55);
        c.fillRect(-0.12, -1.02, 0.2, 1.42);
        c.beginPath(); c.moveTo(-0.12, 0.38); c.lineTo(0.08, 0.38); c.quadraticCurveTo(0.12, 0.62, 0.5, 0.66);
        c.lineTo(0.52, 0.86); c.quadraticCurveTo(-0.12, 0.88, -0.12, 0.38); c.fill(); c.restore();
        c.beginPath(); c.ellipse(-0.42, 0.62, 0.36, 0.13, 0, 0, 7); c.fill();
        c.fillRect(-0.78, 0.5, 0.72, 0.12);
        c.beginPath(); c.ellipse(-0.42, 0.5, 0.36, 0.13, 0, 0, 7); c.fill();
      });
    },
    tennis: function (c) {
      ball(c, function (c) {
        c.beginPath(); c.arc(0, 0, 1, 0, 7); c.fill();
        cut(c, function (c) {
          c.moveTo(-0.82, -0.58); c.bezierCurveTo(-0.1, -0.35, -0.1, 0.35, -0.82, 0.58);
          c.moveTo(0.82, -0.58); c.bezierCurveTo(0.1, -0.35, 0.1, 0.35, 0.82, 0.58);
        }, 0.08);
      });
    },
    golf: function (c) {
      ball(c, function (c) {
        c.beginPath(); c.arc(0, -0.22, 0.68, 0, 7); c.fill();
        cut(c, function (c) {
          for (var y = -0.7; y < 0.3; y += 0.22) for (var x = -0.6; x < 0.6; x += 0.22) {
            var xx = x + ((Math.round(y / 0.22) % 2) ? 0.11 : 0);
            if (xx * xx + (y + 0.22) * (y + 0.22) < 0.42) { c.moveTo(xx + 0.035, y); c.arc(xx, y, 0.035, 0, 7); }
          }
        }, 0.05);
        c.beginPath(); c.moveTo(-0.34, 0.46); c.lineTo(0.34, 0.46); c.lineTo(0.07, 0.6); c.lineTo(0.05, 1); c.lineTo(-0.05, 1); c.lineTo(-0.07, 0.6); c.closePath(); c.fill();
      });
    },
    court: function (c) {        // half-court lines for the gamecenter section
      var w = c.canvas.width, h = c.canvas.height, u = Math.min(w / 1.6, h);
      c.save(); c.translate(w / 2, h * 0.08); c.strokeStyle = '#fff'; c.lineWidth = u * 0.03;
      c.strokeRect(-u * 0.75, 0, u * 1.5, u * 0.88);
      c.strokeRect(-u * 0.24, 0, u * 0.48, u * 0.56);
      c.beginPath(); c.arc(0, u * 0.56, u * 0.24, 0, Math.PI); c.stroke();
      c.beginPath(); c.moveTo(-u * 0.66, 0); c.lineTo(-u * 0.66, u * 0.26); c.arc(0, u * 0.12, u * 0.68, Math.PI - 0.22, 0.22, true); c.lineTo(u * 0.66, 0); c.stroke();
      c.beginPath(); c.arc(0, u * 0.1, u * 0.05, 0, 7); c.fill();
      c.beginPath(); c.arc(0, u * 0.88, u * 0.2, Math.PI, 0); c.stroke();
      c.restore();
    },
    diamond: function (c) {      // a ballpark from above
      var w = c.canvas.width, h = c.canvas.height, u = Math.min(w, h * 1.1);
      c.save(); c.translate(w / 2, h * 0.94); c.beginPath(); c.moveTo(0, 0);
      c.lineTo(-u * 0.46, -u * 0.46); c.quadraticCurveTo(0, -u * 1.02, u * 0.46, -u * 0.46); c.closePath(); c.fill();
      c.globalCompositeOperation = 'destination-out';
      c.beginPath(); c.moveTo(0, -u * 0.08); c.lineTo(-u * 0.2, -u * 0.28); c.lineTo(0, -u * 0.48); c.lineTo(u * 0.2, -u * 0.28); c.closePath(); c.fill();
      c.globalCompositeOperation = 'source-over';
      c.beginPath(); c.arc(0, -u * 0.28, u * 0.035, 0, 7); c.fill();
      c.restore();
    },
    field: function (c) {        // a soft blob field, the background texture of onyxodds.com sections
      var w = c.canvas.width, h = c.canvas.height;
      [[.2, .3, .22], [.78, .25, .18], [.6, .78, .24], [.12, .82, .14]].forEach(function (b) {
        var g = c.createRadialGradient(b[0] * w, b[1] * h, 0, b[0] * w, b[1] * h, b[2] * Math.max(w, h));
        g.addColorStop(0, 'rgba(255,255,255,1)'); g.addColorStop(1, 'rgba(255,255,255,0)');
        c.fillStyle = g; c.fillRect(0, 0, w, h);
      });
    },

    // ── Thanksgiving ─────────────────────────────────────────────
    turkey: function (c) {
      ball(c, function (c) {
        c.save(); c.translate(0, 0.08);
        // tail fan, then radial cuts to separate the feathers
        c.beginPath(); c.moveTo(0.02, 0.26);
        c.arc(0.02, 0.26, 1.0, Math.PI * 1.03, Math.PI * 1.97); c.closePath(); c.fill();
        cut(c, function (c) {
          for (var i = 0; i <= 6; i++) {
            var a = Math.PI * (1.03 + 0.94 * i / 6);
            c.moveTo(0.02 + Math.cos(a) * 0.26, 0.26 + Math.sin(a) * 0.26);
            c.lineTo(0.02 + Math.cos(a) * 1.02, 0.26 + Math.sin(a) * 1.02);
          }
        }, 0.05);
        cut(c, function (c) { c.arc(0.02, 0.26, 0.72, Math.PI * 1.03, Math.PI * 1.97); }, 0.04);
        // body, neck, head
        c.beginPath(); c.ellipse(0.0, 0.42, 0.44, 0.36, 0, 0, 7); c.fill();
        c.beginPath(); c.moveTo(0.1, 0.22);
        c.quadraticCurveTo(0.46, 0.14, 0.44, -0.12);
        c.lineTo(0.2, -0.12); c.quadraticCurveTo(0.2, 0.08, -0.04, 0.2);
        c.closePath(); c.fill();
        c.beginPath(); c.arc(0.33, -0.22, 0.18, 0, 7); c.fill();
        // beak and wattle
        c.beginPath(); c.moveTo(0.48, -0.26); c.lineTo(0.74, -0.18); c.lineTo(0.48, -0.1); c.closePath(); c.fill();
        c.beginPath(); c.ellipse(0.5, -0.02, 0.06, 0.13, 0, 0, 7); c.fill();
        // legs
        c.lineWidth = 0.065; c.lineCap = 'round';
        c.beginPath();
        c.moveTo(-0.1, 0.74); c.lineTo(-0.1, 0.92); c.moveTo(-0.24, 0.94); c.lineTo(0.02, 0.94);
        c.moveTo(0.16, 0.74); c.lineTo(0.16, 0.92); c.moveTo(0.02, 0.94); c.lineTo(0.28, 0.94);
        c.stroke();
        cut(c, function (c) { c.moveTo(0.37, -0.27); c.lineTo(0.38, -0.27); }, 0.075);   // eye
        c.restore();
      });
    },
    leaf: function (c) {
      ball(c, function (c) {
        c.rotate(-0.18);
        mirrored(c, [
          [0, -0.98], [0.26, -0.5], [0.62, -0.6], [0.5, -0.22],
          [1.0, -0.06], [0.58, 0.2], [0.68, 0.46], [0.26, 0.34],
          [0.1, 0.44], [0.09, 0.84]
        ]);
        cut(c, function (c) {                       // veins
          c.moveTo(0, 0.44); c.lineTo(0, -0.74);
          c.moveTo(0, -0.08); c.lineTo(0.56, -0.36); c.moveTo(0, -0.08); c.lineTo(-0.56, -0.36);
          c.moveTo(0, 0.18); c.lineTo(0.44, 0.3); c.moveTo(0, 0.18); c.lineTo(-0.44, 0.3);
        }, 0.05);
      });
    },
    // Trading cards, for the Rips board: two faces, so the rain reads as a
    // mix of cards rather than one shape repeating.
    //
    // The card fills the mask square and the particle gives it its portrait
    // shape, because a card drawn small inside the square sampled out nearly
    // square. Everything on it is sized against the thirteen cells it is
    // actually seen at, not the 56-pixel mask it is drawn in.
    //
    // The capsule is ours: a ball split by a band, with the Onyx mark for the
    // button. Not the red-and-white one, which is Nintendo's.
    // Christmas. All three are built to survive the brightness ramp at a few
    // dozen cells across, which is what killed the wordmark: fine detail
    // dissolves, so these are big filled masses with the detail cut back out
    // as negative space, which the ramp keeps.
    snowflake: function (c) {
      ball(c, function (c) {
        c.lineWidth = 0.13;
        c.beginPath();
        for (var i = 0; i < 6; i++) {
          var a = Math.PI * i / 3, dx = Math.cos(a), dy = Math.sin(a);
          c.moveTo(0, 0); c.lineTo(dx * 0.94, dy * 0.94);
          for (var k = 0; k < 2; k++) {          // two pairs of branches an arm
            var at = 0.44 + k * 0.3, bl = 0.3 - k * 0.1;
            var bx = dx * at, by = dy * at;
            for (var s = -1; s <= 1; s += 2) {
              var b = a + s * 0.7;
              c.moveTo(bx, by);
              c.lineTo(bx + Math.cos(b) * bl, by + Math.sin(b) * bl);
            }
          }
        }
        c.stroke();
        c.beginPath(); c.arc(0, 0, 0.15, 0, 7); c.fill();
      });
    },
    // A burst, drawn as the shell's trails rather than a star: twelve arms
    // from a gap at the centre, alternating long and short the way a real
    // burst does not fall evenly, with a spark left at the end of each long
    // one. The gap matters. Lines meeting in the middle fill with characters
    // and read as a blob at the sizes this falls at.
    firework: function (c) {
      ball(c, function (c) {
        c.lineWidth = 0.09;
        c.beginPath();
        for (var i = 0; i < 12; i++) {
          var a = Math.PI * i / 6, dx = Math.cos(a), dy = Math.sin(a);
          var out = i % 2 ? 0.7 : 0.95;
          c.moveTo(dx * 0.24, dy * 0.24);
          c.lineTo(dx * out, dy * out);
        }
        c.stroke();
        for (var k = 0; k < 12; k += 2) {       // sparks on the long arms
          var b = Math.PI * k / 6;
          c.beginPath();
          c.arc(Math.cos(b) * 0.99, Math.sin(b) * 0.99, 0.065, 0, 7);
          c.fill();
        }
        c.beginPath(); c.arc(0, 0, 0.11, 0, 7); c.fill();
      });
    },
    // A four-point twinkle with a pinched waist, for the confetti layer. It
    // is solid rather than stroked because at a few characters across a
    // stroked star loses its points and turns into a cross.
    sparkle: function (c) {
      ball(c, function (c) {
        c.beginPath();
        for (var i = 0; i < 8; i++) {
          var a = Math.PI * i / 4, r = i % 2 ? 0.18 : 0.96;
          var x = Math.cos(a) * r, y = Math.sin(a) * r;
          if (i) c.lineTo(x, y); else c.moveTo(x, y);
        }
        c.closePath(); c.fill();
      });
    },
    tree: function (c) {
      ball(c, function (c) {
        c.beginPath(); c.rect(-0.13, 0.6, 0.26, 0.34); c.fill();      // trunk
        var tiers = [[-0.14, 0.64, 0.72], [-0.46, 0.32, 0.58], [-0.76, 0.0, 0.44]];
        for (var i = 0; i < tiers.length; i++) {
          c.beginPath();
          c.moveTo(0, tiers[i][0]);
          c.lineTo(tiers[i][2], tiers[i][1]);
          c.lineTo(-tiers[i][2], tiers[i][1]);
          c.closePath(); c.fill();
        }
        c.beginPath();                                                // star
        for (var k = 0; k < 10; k++) {
          var a = -Math.PI / 2 + Math.PI * k / 5, rr = k % 2 ? 0.06 : 0.14;
          var x = Math.cos(a) * rr, y = -0.86 + Math.sin(a) * rr;
          if (k) c.lineTo(x, y); else c.moveTo(x, y);
        }
        c.closePath(); c.fill();
        cut(c, function (c) {                                         // baubles
          c.moveTo(-0.3, 0.44); c.lineTo(-0.29, 0.44);
          c.moveTo(0.28, 0.5); c.lineTo(0.29, 0.5);
          c.moveTo(-0.2, 0.12); c.lineTo(-0.19, 0.12);
          c.moveTo(0.21, 0.18); c.lineTo(0.22, 0.18);
          c.moveTo(0.02, -0.2); c.lineTo(0.03, -0.2);
        }, 0.14);
      });
    },
    gift: function (c) {
      ball(c, function (c) {
        c.beginPath(); c.rect(-0.8, -0.26, 1.6, 1.08); c.fill();       // box
        c.beginPath(); c.rect(-0.92, -0.54, 1.84, 0.28); c.fill();     // lid
        c.beginPath(); c.ellipse(-0.27, -0.74, 0.27, 0.2, -0.45, 0, 7); c.fill();
        c.beginPath(); c.ellipse(0.27, -0.74, 0.27, 0.2, 0.45, 0, 7); c.fill();
        c.beginPath(); c.arc(0, -0.58, 0.1, 0, 7); c.fill();           // knot
        cut(c, function (c) {
          c.moveTo(0, -0.5); c.lineTo(0, 0.86);                        // ribbon
          c.moveTo(-0.92, -0.26); c.lineTo(0.92, -0.26);               // lid seam
        }, 0.1);
      });
    },
    cardBall: function (c) { cardFace(c, function (c, w, h) {
      var R = w * 0.25, cx = w / 2, cy = h / 2;
      c.save(); c.globalCompositeOperation = 'destination-out';
      c.beginPath(); c.arc(cx, cy, R, 0, 7); c.fill(); c.restore();
      c.beginPath(); c.rect(cx - R, cy - R * 0.2, R * 2, R * 0.4); c.fill();
      c.save(); c.globalCompositeOperation = 'destination-out';
      c.beginPath(); c.arc(cx, cy, R * 0.36, 0, 7); c.fill(); c.restore();
    }); },
    cardSport: function (c) { cardFace(c, function (c, w, h, plate, r) {
      // A football. The card's inner panel goes dark and the ball is lit
      // inside it: a light ball on a light card merges into the frame however
      // thick the outline, because at thirteen cells there is no room for a
      // card edge, a frame, a halo and a ball all at once.
      //
      // The laces are why the card is the size it is. At thirteen cells across
      // there was no room for them: three ticks took a third of the ball and
      // read as dots, two landed one on a cell and one between cells so only
      // one drew. The card is nearly twice that now and the ball is a dozen
      // cells wide, which is enough for four of them a cell apart.
      // tools/shape-grid.js shows whether they land, at the size they land at.
      c.save(); c.globalCompositeOperation = 'destination-out';
      c.beginPath(); plate(c, w * 0.23, h * 0.21, w * 0.77, h * 0.79, r * 0.6); c.fill();
      c.restore();
      var cx = w / 2, cy = h / 2;
      c.save(); c.translate(cx, cy); c.scale(w * 0.26, w * 0.38);
      c.beginPath(); c.moveTo(-1.02, 0);
      c.bezierCurveTo(-0.62, -0.72, 0.62, -0.72, 1.02, 0);
      c.bezierCurveTo(0.62, 0.72, -0.62, 0.72, -1.02, 0);
      c.fill(); c.restore();
      c.save(); c.globalCompositeOperation = 'destination-out';
      c.lineWidth = w * 0.06; c.lineCap = 'butt'; c.beginPath();
      for (var i = -1.0; i <= 1.0; i++) {
        var lx = cx + i * w * 0.13;
        c.moveTo(lx, cy - h * 0.072); c.lineTo(lx, cy + h * 0.072);
      }
      c.stroke(); c.restore();
    }); },
    acorn: function (c) {
      ball(c, function (c) {
        c.beginPath(); c.moveTo(-0.66, -0.16);
        c.bezierCurveTo(-0.66, 0.96, 0.66, 0.96, 0.66, -0.16); c.closePath(); c.fill();
        c.beginPath(); c.ellipse(0, -0.26, 0.78, 0.36, 0, 0, 7); c.fill();
        cut(c, function (c) {
          for (var i = -3; i <= 3; i++) { c.moveTo(i * 0.2, -0.58); c.lineTo(i * 0.2, 0.04); }
          c.moveTo(-0.76, -0.1); c.lineTo(0.76, -0.1);
        }, 0.04);
        c.lineWidth = 0.12; c.lineCap = 'round';
        c.beginPath(); c.moveTo(0, -0.54); c.lineTo(0.03, -0.9); c.stroke();
      });
    },
    pumpkin: function (c) {
      ball(c, function (c) {
        [[0, 0.78], [0.42, 0.56], [-0.42, 0.56], [0.72, 0.38], [-0.72, 0.38]].forEach(function (p) {
          c.beginPath(); c.ellipse(p[0], 0.1, p[1], 0.76, 0, 0, 7); c.fill();
        });
        cut(c, function (c) {
          [0.38, -0.38, 0.68, -0.68].forEach(function (x) {
            c.moveTo(x, -0.6); c.bezierCurveTo(x * 1.1, -0.1, x * 1.1, 0.4, x, 0.74);
          });
        }, 0.035);
        c.lineWidth = 0.12; c.lineCap = 'round';
        c.beginPath(); c.moveTo(0, -0.62); c.lineTo(0.04, -0.92); c.stroke();
      });
    },
    wheat: function (c) {
      ball(c, function (c) {
        c.lineWidth = 0.07; c.lineCap = 'round';
        c.beginPath(); c.moveTo(0, 0.98); c.quadraticCurveTo(-0.1, 0.3, 0, -0.5); c.stroke();
        for (var i = 0; i < 6; i++) {
          var y = -0.52 + i * 0.26, sp = 0.16 + i * 0.055;
          [1, -1].forEach(function (s) {
            c.save(); c.translate(s * sp, y); c.rotate(s * 0.7);
            c.beginPath(); c.ellipse(0, 0, 0.085, 0.2, 0, 0, 7); c.fill(); c.restore();
          });
        }
        c.beginPath(); c.ellipse(0, -0.78, 0.085, 0.2, 0, 0, 7); c.fill();
      });
    }
  };

  // Falling particles draw a real silhouette from SHAPES, rasterised once into
  // an alpha grid here, then sampled per particle with its own rotation and
  // size. So a leaf on the wind is the same shape as the one in the art
  // row rather than a lookalike, and a board can fall something else entirely
  // by naming it: data-ox-fall="card".
  // Exposed so the shape grid can be inspected at the size it is drawn at.
  if (typeof window !== 'undefined') window.__oxShapes = SHAPES;

  var LEAFN = 56, FALLMASKS = {};
  function fallMask(name) {
    if (FALLMASKS[name]) return FALLMASKS[name];
    var c = document.createElement('canvas'); c.width = c.height = LEAFN;
    var g = c.getContext('2d'); g.fillStyle = '#fff'; g.strokeStyle = '#fff';
    (SHAPES[name] || SHAPES.leaf)(g);
    var d = g.getImageData(0, 0, LEAFN, LEAFN).data, a = new Float32Array(LEAFN * LEAFN);
    for (var i = 0; i < a.length; i++) a[i] = d[i * 4 + 3] / 255;
    FALLMASKS[name] = a; return a;
  }

  // ── the renderer ───────────────────────────────────────────────
  var arts = [];
  function Art(cv) {
    this.cv = cv; this.ctx = cv.getContext('2d');
    this.shape = SHAPES[cv.dataset.oxArt] || SHAPES.mark;
    this.tone = TONES[cv.dataset.oxTone] || TONES.purple;
    this.cell = +cv.dataset.oxCell || 0;
    this.fade = cv.dataset.oxFade !== '0';
    this.calm = +cv.dataset.oxCalm || 1;    // < 1 = a quieter wave
    // data-ox-lens="0": no pointer bulge and no ripple ring. On a hero where
    // the pointer is supposed to shed falling shapes, the lens read as a
    // competing water ripple underneath them.
    this.lens = cv.dataset.oxLens !== '0';
    this.mx = -1e4; this.my = -1e4; this.tx = -1e4; this.ty = -1e4;
    this.visible = false; this.t0 = performance.now();
    // data-ox-fall: the pointer sheds shapes that drift down and fade.
    // They keep falling after the pointer has gone, which is the whole charm
    // of it, so the frame loop stays awake while any are still in the air.
    this.fall = []; this.fallOn = cv.dataset.oxFall !== undefined;
    // data-ox-fall names what falls. A comma separated list falls a mix,
    // picked per particle: one shape repeating reads as a pattern, not as a
    // handful of cards.
    this.fallShapes = (cv.dataset.oxFall || 'mark').split(',')
      .map(function (s) { return s.trim(); }).filter(Boolean);
    this.fallShape = this.fallShapes[0];
    // Flat things keep their face to the viewer and rock; only a leaf tumbles.
    // "Flat" means a made object rather than something organic: it keeps its
    // face to the viewer, rocks instead of tumbling, falls at a steady rate
    // and is drawn solid. A leaf tumbles because leaves do; a card or a logo
    // turning end over end just looks like a mistake.
    this.flat = this.fallShapes.every(function (s) {
      return s.indexOf('card') === 0 || s === 'mark' || s === 'wordmark';
    });
    // Only a card is taller than it is wide. The Onyx mark is drawn to fill
    // its square, so narrowing it would squash the logo.
    this.portrait = this.fallShapes.every(function (s) { return s.indexOf('card') === 0; });
    this.fallTone = TONES[cv.dataset.oxFallTone] || TONES.purple;
    // data-ox-fall="firework" is not a shape that falls, it is a different
    // physics. Confetti drifts down; a firework goes UP, and that is the whole
    // difference between a New Year page and a snow globe. A shell climbs from
    // below the canvas, arcs toward whatever the pointer is nearest, and bursts
    // at the top of its arc into sparks that fly out, slow, and fall.
    this.fw = this.fallShapes[0] === 'firework';
    // Bursts come in more than one colour, so the palette is a list and each
    // shell picks one. A single colour repeating reads as a loop; this is the
    // same reasoning as the comma separated shape list above.
    this.fallTones = (cv.dataset.oxFallTones || '').split(',')
      .map(function (s) { return TONES[s.trim()]; }).filter(Boolean);
    if (!this.fallTones.length) this.fallTones = [this.fallTone];
    // data-ox-rain="1.6": that many a second drift in from above the canvas
    // whether or not anyone is pointing at it, so the page rains on its own
    // and the pointer trail is an extra rather than the only way to see any.
    this.rain = +cv.dataset.oxRain || 0;
    // data-ox-idle: the longest this canvas may go between redraws when
    // nothing is happening to it, in ms. One global 20fps meant a full-bleed
    // ambient texture redrew as often as something being pointed at, and on
    // a slow device that one canvas was 350ms of every second. It also meant
    // every canvas redrew on the same tick, so the cost arrived in one spike
    // instead of spread out; lastDraw is seeded at random to stagger them.
    this.idleGap = +cv.dataset.oxIdle || 48;
    this.lastDraw = performance.now() - Math.random() * this.idleGap;
    this.lastSpawn = 0; this.lastRain = 0;
    this.resize();
    var self = this;
    var move = function (e) {
      var r = cv.getBoundingClientRect();
      self.tx = (e.clientX - r.left) / self.cw; self.ty = (e.clientY - r.top) / self.ch;
      // entering: jump straight to the pointer (easing in from -1e4 took 2-3 s to arrive)
      if (self.mx < -1e3) { self.mx = self.tx; self.my = self.ty; }
      self.hot = true;
      if (self.fallOn && !REDUCED) {
        var nw = performance.now();
        // pointer speed in cells per second, so leaves can be thrown along the
        // direction of the swipe and shoved aside as it passes
        var gap = nw - (self.pt || nw - 16);
        if (gap > 0) {
          var ivx = (self.tx - (self.ptx === undefined ? self.tx : self.ptx)) * 1000 / gap;
          var ivy = (self.ty - (self.pty === undefined ? self.ty : self.pty)) * 1000 / gap;
          // a dropped frame should not read as a flick across the whole hero
          self.pvx = Math.max(-140, Math.min(140, ivx));
          self.pvy = Math.max(-140, Math.min(140, ivy));
        }
        self.pt = nw; self.ptx = self.tx; self.pty = self.ty;
        if (self.fw) {
          // A shell takes about a second to climb, so firing one per frame
          // would put fifty in the air for one sweep of the hand. Far enough
          // apart that each one is watchable, and a press always fires.
          if (e.type === 'pointerdown' || nw - self.lastSpawn > 420) {
            self.lastSpawn = nw;
            self.launch(self.tx, self.ty);
          }
        } else if (nw - self.lastSpawn > 26) {
          self.lastSpawn = nw;
          self.shed(self.tx, self.ty);
          // a fast drag lays down a denser trail, so the cascade keeps up
          if (Math.abs(self.pvx) + Math.abs(self.pvy) > 26) self.shed(self.tx, self.ty);
        }
      }
      if (REDUCED) self.draw(performance.now()); else loop();
    };
    var host = cv.closest('[data-ox-host]') || cv;
    host.addEventListener('pointermove', move, {passive: true});
    host.addEventListener('pointerdown', move, {passive: true});
    host.addEventListener('pointerleave', function () { self.tx = -1e4; self.ty = -1e4; self.hot = false; if (REDUCED) self.draw(performance.now()); });
  }
  Art.prototype.resize = function () {
    var cv = this.cv, w = cv.clientWidth, h = cv.clientHeight;
    if (!w || !h) return false;
    var dpr = Math.min(2, window.devicePixelRatio || 1);
    var fs = this.cell || Math.max(6, Math.min(11, Math.round(w / 120)));
    this.fs = fs; this.cw = fs * 0.62; this.ch = fs * 1.02;
    this.cols = Math.floor(w / this.cw); this.rows = Math.floor(h / this.ch);
    cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr);
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    // the shape at 2x the grid, sampled with displacement each frame
    var mw = this.cols * 2, mh = this.rows * 2;
    var m = document.createElement('canvas'); m.width = mw; m.height = mh;
    var mc = m.getContext('2d'); mc.fillStyle = '#fff'; mc.strokeStyle = '#fff';
    this.shape(mc);
    var px = mc.getImageData(0, 0, mw, mh).data, a = new Float32Array(mw * mh);
    for (var i = 0; i < a.length; i++) a[i] = px[i * 4 + 3] / 255;
    // A canvas that exists only to carry falling cards has shape "none", so
    // every one of its cells sampled an empty mask and was thrown away. On the
    // Rips hero that was fourteen thousand cells of trigonometry a frame, all
    // of it discarded. Notice once, here, and skip the pass entirely.
    this.blank = true;
    for (var bi = 0; bi < a.length; bi++) { if (a[bi] > 0.02) { this.blank = false; break; } }
    this.mask = a; this.mw = mw; this.mh = mh;
    this.w = w; this.h = h;
    return true;
  };
  // ── fireworks ────────────────────────────────────────────────
  // A shell, fired from below the bottom edge toward (tx, ty). Everything is
  // in grid cells per second, so it climbs at the same apparent speed on a
  // phone as on a desktop even though the grids differ by a factor of three.
  var GRAV = 54;      // cells per second per second, for shells and sparks
  Art.prototype.launch = function (tx, ty) {
    if (REDUCED || this.fall.length > 1100) return;
    var r = Math.random, cols = this.cols, rows = this.rows;
    // Aim somewhere in the upper half by default. A shell that bursts low
    // puts its sparks behind the headline instead of above it.
    if (tx === undefined || tx < -1e3) {
      tx = cols * (0.12 + r() * 0.76);
      // Burst high. The copy band starts at 39% of the hero on desktop and
      // 25% on a phone, and a shell aimed at 46% detonates directly on the
      // sub-line. Sparks still rain down through it, which is the part worth
      // keeping; it is the dense centre that should be in the sky.
      ty = rows * (0.09 + r() * 0.23);
    } else {
      tx += (r() - 0.5) * cols * 0.1;
      ty += (r() - 0.5) * rows * 0.14;
    }
    ty = Math.max(rows * 0.08, Math.min(rows * 0.82, ty));
    var y0 = rows + 2, rise = Math.max(4, y0 - ty);
    // The speed that just reaches the target height under gravity, so the
    // burst happens where it was aimed rather than wherever the shell ran out.
    var v = Math.sqrt(2 * GRAV * rise), ttop = v / GRAV;
    // Launch from under the target rather than from a random corner: a shell
    // crossing the whole width to reach the pointer reads as a thrown object.
    var x0 = Math.max(0, Math.min(cols, tx + (r() - 0.5) * cols * 0.22));
    this.fall.push({
      fw: 1, k: 0, x: x0, y: y0, vx: (tx - x0) / ttop, vy: -v,
      ti: (r() * this.fallTones.length) | 0,
      age: 0, life: ttop + 0.4
    });
  };
  // The burst. Sparks fly out on a circle in SCREEN space, which is not a
  // circle in grid space: a cell is about 1.6 times taller than it is wide, so
  // the vertical component is divided by that or every burst comes out as an
  // upright oval.
  Art.prototype.burst = function (x, y, ti) {
    var r = Math.random;
    // Density is the whole thing. Forty sparks spread over ninety cells and
    // lingering three seconds is not a firework, it is forty dots drifting,
    // which is exactly what snow looks like, which is what Jordan saw. What
    // makes a burst read is that a lot of light appears at one point at one
    // instant, flies out together, and is gone.
    var n = 132 + ((r() * 48) | 0);
    // Speeds are a narrow band, not a range. Spread them and the ring smears
    // into a cloud; keep them close and the sparks stay a shell with an edge,
    // which is the shape the eye recognises. The inner quarter is genuinely
    // slower, so the middle is still filling while the edge is racing away.
    var off = r() * 6.283;
    for (var i = 0; i < n; i++) {
      var a = off + (i / n) * 6.283 + (r() - 0.5) * 0.1;
      var inner = i % 4 === 0;
      var s = (inner ? 19 + r() * 6 : 46 + r() * 10);
      this.fall.push({
        fw: 1, k: 1, x: x, y: y,
        vx: Math.cos(a) * s, vy: Math.sin(a) * s / 1.6,
        // Short. A spark that hangs for three seconds has stopped being an
        // explosion and started being weather.
        ti: ti, age: 0, life: (inner ? 0.75 : 0.95) + r() * 0.45
      });
    }
  };
  // One leaf, dropped at the pointer. Everything is in grid cells per second,
  // so a leaf falls at the same apparent speed whatever the cell size.
  Art.prototype.shed = function (x, y, drifting) {
    // Particle size is in grid cells, and a phone has a third of the columns a
    // desktop does, so a card sized for the desktop hero covered a quarter of
    // the phone one. Scale the size and the count with the width of the grid.
    var k = this.flat ? Math.max(0.45, Math.min(1, this.cols / 150)) : 1;
    // How many may be in the air at once. A trading card is drawn at twice the
    // radius of a logo and in portrait, so it covers roughly four times the
    // area: nine cards fill a hero that nine logos leave empty. Sharing one cap
    // between them is what made the logos read as stop-start, because nothing
    // new could arrive until one of the nine had finished falling.
    var cap = this.flat ? (this.portrait ? Math.max(4, Math.round(9 * k))
                                         : Math.max(8, Math.round(22 * k)))
                        : 46;
    if (this.fall.length > cap) return;
    var r = Math.random;
    this.fall.push({
      x: x + (r() - 0.5) * 2.2, y: y + (r() - 0.5) * 1.3,
      // In cells. A card needs more than a leaf: it is read by its straight
      // edges and its frame, and both need several cells each to exist.
      // Cards are big: a smaller one has no room for the laces, which is the
      // detail that makes the football a football rather than a lozenge.
      r: this.flat ? (this.portrait ? 13.5 + r() * 5 : 7 + r() * 3) * k
                   : 7.2 + r() * 4.6,
      // A card barely turns. Even a slow spin walks it to 90 degrees over a
      // ten second fall, and on its edge it is a stick, not a card.
      sh: this.fallShapes[(r() * this.fallShapes.length) | 0],
      rot: this.flat ? (r() - 0.5) * 0.36 : r() * 6.283,
      spin: (r() - 0.5) * (this.flat ? 0.1 : 3.4),
      // thrown along the swipe, then it bleeds off and it falls. One that
      // drifted in from above was never thrown, so it starts on the fall.
      vx: drifting ? (r() - 0.5) * 2.2 : (this.pvx || 0) * 0.3 + (r() - 0.5) * 3,
      // One that drifted in from above is already falling when it arrives,
      // rather than accelerating from nothing just inside the top edge.
      vy: drifting ? (this.flat ? 9 + r() * 6 : 1.4 + r() * 1.6)
                   : (this.pvy || 0) * 0.22 + (r() - 0.5) * 2,
      // The speed it settles to falling at, in cells a second. A card falls
      // several times faster than a leaf: at the leaf's pace it needed twenty
      // seconds to cross the hero, so it faded out halfway down and the rain
      // read as stuck rather than falling.
      term: this.flat ? 15 + r() * 9 : 2.6 + r() * 3.6,
      swayA: 1.4 + r() * 3, swayF: 0.8 + r() * 1.5, ph: r() * 6.283,
      // long enough to cross the hero rather than fade out halfway down it
      age: 0, life: drifting ? (this.flat ? 7 + r() * 3 : 9 + r() * 5)
                              : (this.flat ? 5 + r() * 2 : 4.2 + r() * 3.4)
    });
  };
  // Drop whatever is due from above the top edge. Called each frame; the rate
  // is per second, so it does not change with the frame rate or the cell size.
  Art.prototype.pour = function (now) {
    if (!this.rain || REDUCED || !this.cols) return;
    if (!this.lastRain) { this.lastRain = now; return; }
    // Carry the fraction rather than discarding it. Resetting the clock on
    // every drop threw away whatever was owed below a whole one, so the real
    // rate sat under the requested one and the spacing wandered, which is what
    // reads as an uneven rhythm. Capped so a long frame, or a tab coming back
    // from the background, arrives as a few rather than as a clump.
    this.owed = Math.min(3, (this.owed || 0)
                            + (now - this.lastRain) / 1000 * this.rain);
    this.lastRain = now;
    while (this.owed >= 1) {
      this.owed -= 1;
      // Fireworks go off near the pointer when there is one, because that is
      // what the pointer is for here, and at random when there is not: most
      // visitors are on a phone and will never have one.
      if (this.fw) this.launch(this.tx, this.ty);
      else this.shed(Math.random() * this.cols, -9, true);
    }
  };
  Art.prototype.at = function (x, y) {
    var xi = Math.round(x * 2), yi = Math.round(y * 2);
    if (xi < 0 || yi < 0 || xi >= this.mw || yi >= this.mh) return 0;
    return this.mask[yi * this.mw + xi];
  };
  Art.prototype.draw = function (now) {
    if (!this.mask) return;
    var t = REDUCED ? 0 : (now - this.t0) / 1000 * this.calm, c = this.ctx, L = RAMP.length - 1;
    var dt = Math.min(100, now - (this.tl || now)), ez = 1 - Math.pow(0.6, dt / 16.7);
    this.tl = now;
    this.mx += (this.tx - this.mx) * ez; this.my += (this.ty - this.my) * ez;
    if (this.tx < -1e3) { this.mx = this.tx; this.my = this.ty; }
    var R = Math.max(6, this.cols * 0.07), R2 = R * R, rows = this.rows, cols = this.cols;
    var buckets = [[], [], [], [], [], [], [], []];

    // Every sine in the cell loop below is a function of x alone, of y alone,
    // or of x - y. None of them is a function of both, so none of them has to
    // be evaluated per cell: a 229 x 60 grid did 55,000 of them a frame where
    // 520 would do. This is the whole of the lag on anything but a fast
    // desktop; the shapes and the motion are unchanged.
    var cosX = this.cx13, sinX = this.sx11, diag = this.dg07;
    if (!this.blank && (!cosX || cosX.length !== cols)) {
      cosX = this.cx13 = new Float32Array(cols);
      sinX = this.sx11 = new Float32Array(cols);
      diag = this.dg07 = new Float32Array(cols + rows + 1);
    }
    var swirl = Math.sin(t * 2.2);
    if (!this.blank) {
      for (var px = 0; px < cols; px++) {
        cosX[px] = Math.cos(px * 0.13 + t * 1.1) * 0.25;
        sinX[px] = Math.sin(px * 0.11 + t * 0.9);
      }
      for (var pd = 0; pd < diag.length; pd++) diag[pd] = Math.sin((pd - rows) * 0.07 + t * 1.3);
    }

    var gridRows = this.blank ? 0 : rows;    // blank: nothing to walk
    for (var y = 0; y < gridRows; y++) {
      var fade = this.fade ? 1 - 0.62 * (y / rows) : 1;
      var sw = Math.sin(y * 0.21 + t * 1.4) * 0.55;
      var cosY = Math.cos(y * 0.19 - t * 0.6);
      for (var x = 0; x < cols; x++) {
        var dx = x - this.mx, dy = (y - this.my) * 1.6, d2 = dx * dx + dy * dy;
        var k = (this.lens && d2 < R2 * 9) ? Math.exp(-d2 / R2) : 0;
        // the lens: cells near the pointer sample the shape further out, so
        // the letters bulge and swirl around it like the onyxodds.com footer
        var sx = x + sw - dx * k * 0.42 + dy * k * 0.18 * swirl;
        var sy = y + cosX[x] - dy / 1.6 * k * 0.42;
        var m = this.at(sx, sy);
        if (m < 0.08) continue;
        var v = m * (0.6 + 0.22 * sinX[x] * cosY + 0.18 * diag[x - y + rows]);
        if (k > 0.02) v += k * 0.45 * Math.sin(Math.sqrt(d2) * 0.7 - t * 6);
        v = v < 0 ? 0 : v > 1 ? 1 : v;
        var ch = RAMP.charAt(1 + Math.floor(v * (L - 1)));
        var b = Math.min(7, Math.floor((0.28 + 0.72 * v) * fade * 8));
        buckets[b].push(ch, x, y);
      }
    }
    // ── falling leaves ───────────────────────────────────────────
    // Advanced and drawn into their own buckets so they can carry a warmer
    // colour than the shape behind them, but through the same ramp and the
    // same grid, so they read as part of the art rather than sprites on top.
    var lb = null, lbT = null;
    if (this.fall.length) {
      var ds = dt / 1000;
      // One set of eight brightness buckets per colour, rather than one set
      // overall: a burst picks its colour per shell, and the whole point of
      // the ramp is that everything in a bucket is drawn in one fillStyle.
      lbT = [];
      var bkOf = function (ti) {
        return lbT[ti] || (lbT[ti] = [[], [], [], [], [], [], [], []]);
      };
      lb = bkOf(0);
      for (var li = this.fall.length - 1; li >= 0; li--) {
        var lf = this.fall[li];
        lf.age += ds;

        // A firework is not a leaf and shares none of the code below: no
        // terminal velocity, no sway, no tumbling silhouette. It is a point of
        // light with a trail, which is all a spark ever is.
        if (lf.fw) {
          // Sparks are light, so they hang: gravity bites them at about half
          // the rate it pulls the shell down.
          lf.vy += GRAV * ds * (lf.k ? 0.5 : 1);
          // How far a spark gets is speed / -ln(drag), so drag sets the
          // radius of a burst as much as the speed does. At 0.2 a spark
          // covered about six tenths of its speed in cells, and every burst
          // came out the size of a thumbprint on a grid 229 cells wide.
          if (lf.k) { var dg = Math.pow(0.36, ds); lf.vx *= dg; lf.vy *= dg; }
          lf.x += lf.vx * ds; lf.y += lf.vy * ds;
          // The shell bursts at the top of its arc, where it stops climbing.
          if (!lf.k && (lf.vy >= -3 || lf.age >= lf.life)) {
            if (lf.y > -2) this.burst(lf.x, lf.y, lf.ti);
            this.fall.splice(li, 1); continue;
          }
          if (lf.age > lf.life || lf.y > rows + 4) { this.fall.splice(li, 1); continue; }
          // Sparks fade over their whole life; a shell stays lit until it goes.
          var fa = lf.k ? Math.min(1, lf.age / 0.05)
                          * Math.min(1, (lf.life - lf.age) / (lf.life * 0.62))
                        : 1;
          // The trail is what makes a moving dot read as a spark rather than
          // as dust: a few cells back along its own velocity, dimming.
          // The trail is sampled in SECONDS back along the velocity, so the
          // step has to be big enough that a spark moving at twenty cells a
          // second lands on a different cell each time. At 0.022 it did not:
          // every sample rounded to the cell the head was already on, and the
          // whole burst read as a scatter of dots instead of radial streaks.
          // Five samples at 0.05s is about eleven cells of streak at burst
          // speed. A spark drawn as one cell is a speck; drawn as a ray
          // pointing away from a common centre it is unmistakably a firework,
          // and it is the rays, not the dots, that the eye reads.
          var tn2 = lf.k ? 5 : 4, tg = bkOf(lf.ti);
          for (var ti3 = 0; ti3 < tn2; ti3++) {
            var tf = 1 - ti3 / tn2, step = ti3 * (lf.k ? 0.05 : 0.019);
            var cx2 = Math.round(lf.x - lf.vx * step);
            var cy2 = Math.round(lf.y - lf.vy * step);
            if (cx2 < 0 || cy2 < 0 || cx2 >= cols || cy2 >= rows) continue;
            // Linear along the trail, not squared: squared put four cells in
            // five down in the bottom two buckets, so a burst that was dense
            // in cells was still faint in light. And the same brightness floor
            // the leaf path uses, for the same reason it exists there: below
            // it a lit cell reads as dirt on the texture rather than as a
            // spark above it.
            var fv = fa * tf;
            if (fv < 0.06) continue;
            fv = 0.42 + 0.58 * fv;
            tg[Math.min(7, Math.floor(fv * 8))]
              .push(RAMP.charAt(1 + Math.floor(fv * (L - 1))), cx2, cy2);
          }
          continue;
        }

        // The pointer shoves leaves out of its way and drags them round it, so
        // moving through the cascade parts it instead of passing through. The
        // swirl term is what makes them curl rather than just scatter.
        if (this.tx > -1e3) {
          var px = lf.x - this.tx, py = (lf.y - this.ty) * 1.6;
          var pd2 = px * px + py * py, PR = 8;
          if (pd2 < PR * PR && pd2 > 0.01) {
            var pd = Math.sqrt(pd2), near = 1 - pd / PR;
            var sp = Math.min(70, Math.sqrt((this.pvx || 0) * (this.pvx || 0) + (this.pvy || 0) * (this.pvy || 0)));
            var shove = near * (7 + sp * 0.55) * ds;
            lf.vx += (px / pd) * shove + (-py / pd) * near * sp * 0.14 * ds;
            lf.vy += (py / pd) * shove * 0.5 + (px / pd) * near * sp * 0.11 * ds;
          }
        }

        // sideways motion bleeds off; downward settles back to a falling leaf
        var damp = Math.pow(0.1, ds);
        lf.vx *= damp;
        lf.vy += (lf.term - lf.vy) * Math.min(1, 2.6 * ds);

        lf.x += (lf.vx + Math.sin(lf.age * lf.swayF + lf.ph) * lf.swayA) * ds;
        lf.y += lf.vy * ds;
        lf.rot += lf.spin * ds;
        if (lf.age > lf.life || lf.y > rows + 3) { this.fall.splice(li, 1); continue; }
        // in for a quarter second, out over the last second and a bit
        var la = Math.min(1, lf.age / 0.25) * Math.min(1, (lf.life - lf.age) / 1.2);
        // The leaf itself, sampled from the real maple silhouette rather than
        // approximated. A lobed blob never read as a leaf at any size; this is
        // the same shape the art row draws, rotated per particle.
        var LM = fallMask(lf.sh || this.fallShape), LN = LEAFN;
        var cs = Math.cos(lf.rot), sn = Math.sin(lf.rot);
        // A card is taller than it is wide; a leaf is drawn in a square.
        var rx = this.portrait ? lf.r * 0.72 : lf.r, ry = lf.r;
        var x0 = Math.max(0, Math.floor(lf.x - rx - 1)), x1 = Math.min(cols - 1, Math.ceil(lf.x + rx + 1));
        var y0 = Math.max(0, Math.floor(lf.y - ry / 1.6 - 1)), y1 = Math.min(rows - 1, Math.ceil(lf.y + ry / 1.6 + 1));
        for (var ly = y0; ly <= y1; ly++) {
          for (var lx = x0; lx <= x1; lx++) {
            var ex = lx - lf.x, ey = (ly - lf.y) * 1.6;    // cells are taller than wide
            // rotate the sample back into the leaf's own frame
            var u = ex * cs + ey * sn, v = -ex * sn + ey * cs;
            if (u < -rx || u > rx || v < -ry || v > ry) continue;
            var mx = ((u / rx) * 0.5 + 0.5) * (LN - 1);
            var my = ((v / ry) * 0.5 + 0.5) * (LN - 1);
            var m = LM[(my | 0) * LN + (mx | 0)];
            if (m < 0.25) continue;
            var lv = m * la;
            if (lv < 0.08) continue;
            // Same brightness floor the shape pass uses, or they read as dirt.
            // Flat shapes get a higher one: a card is a big solid area, so at
            // the leaf's floor it sat at the same value as the texture behind
            // it and disappeared into it.
            var floor = this.flat ? 0.4 : 0.34;
            lb[Math.min(7, Math.floor((floor + (1 - floor) * lv) * 8))]
              .push(RAMP.charAt(1 + Math.floor(lv * (L - 1))), lx, ly);
          }
        }
      }
    }

    c.clearRect(0, 0, this.w, this.h);
    c.font = '500 ' + this.fs + 'px "Geist Mono", ui-monospace, Menlo, monospace';
    c.textBaseline = 'top';
    var tn = this.tone;
    for (var bi = 0; bi < 8; bi++) {
      var arr = buckets[bi]; if (!arr.length) continue;
      c.fillStyle = 'rgba(' + tn[0] + ',' + tn[1] + ',' + tn[2] + ',' + ((bi + 1) / 8).toFixed(3) + ')';
      for (var j = 0; j < arr.length; j += 3) c.fillText(arr[j], arr[j + 1] * this.cw, arr[j + 2] * this.ch);
    }
    if (lbT) {
      for (var tg2 = 0; tg2 < lbT.length; tg2++) {
        var grp = lbT[tg2]; if (!grp) continue;
        var ln = this.fallTones[tg2] || this.fallTone;
        for (var bl = 0; bl < 8; bl++) {
          var la2 = grp[bl]; if (!la2.length) continue;
          c.fillStyle = 'rgba(' + ln[0] + ',' + ln[1] + ',' + ln[2] + ',' + ((bl + 1) / 8).toFixed(3) + ')';
          for (var jl = 0; jl < la2.length; jl += 3) c.fillText(la2[jl], la2[jl + 1] * this.cw, la2[jl + 2] * this.ch);
        }
      }
    }
  };

  // one clock for every canvas, only while something is on screen: the one under the
  // pointer redraws every frame so it tracks instantly; idle ones breathe at ~20 fps
  var running = false;
  function tick(now) {
    running = false;
    if (document.hidden) return;
    var any = false;
    arts.forEach(function (a) {
      if (!a.visible) return;
      any = true;
      // Anything still in the air keeps its canvas on the full frame clock, so
      // it does not stutter once the pointer has gone, and a canvas that rains
      // always has something coming. Halving that to 30fps was tried and is
      // worse: the same work arrives in half as many frames, so it lands in
      // one budget instead of two and drops the frame it lands in. Everything
      // else redraws at its own cadence, which for an ambient texture nobody
      // is looking at is far slower than the screen.
      a.pour(now);
      if (a.hot || a.fall.length || a.rain || now - a.lastDraw >= a.idleGap) {
        a.lastDraw = now;
        a.draw(now);
      }
    });
    if (any) loop();
  }
  function loop() { if (!running && !REDUCED) { running = true; requestAnimationFrame(tick); } }
  var io = 'IntersectionObserver' in window ? new IntersectionObserver(function (es) {
    es.forEach(function (e) {
      var a = e.target._oxArt; if (!a) return;
      a.visible = e.isIntersecting;
      if (a.visible) { if (!a.mask) a.resize(); a.draw(performance.now()); loop(); }
    });
  }, {rootMargin: '80px'}) : null;

  // a canvas that changes size (a card's text wraps, fonts land) gets a fresh grid
  var ro = 'ResizeObserver' in window ? new ResizeObserver(function (es) {
    es.forEach(function (e) { var a = e.target._oxArt; if (a && a.resize()) a.draw(performance.now()); });
  }) : null;
  function mount(cv) {
    if (cv._oxArt) return cv._oxArt;
    var a = new Art(cv); cv._oxArt = a; arts.push(a);
    if (ro) ro.observe(cv);
    if (io) io.observe(cv); else { a.visible = true; loop(); }
    return a;
  }
  function scan(root) { (root || document).querySelectorAll('canvas[data-ox-art]').forEach(mount); }
  var rz = 0;
  window.addEventListener('resize', function () {
    clearTimeout(rz);
    rz = setTimeout(function () { arts.forEach(function (a) { if (a.resize()) a.draw(performance.now()); }); }, 120);
  });
  document.addEventListener('visibilitychange', function () { if (!document.hidden) loop(); });
  // the mono face lands after first paint; redraw so cells use it
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(function () { arts.forEach(function (a) { a.draw(performance.now()); }); });

  window.OnyxArt = {mount: mount, scan: scan, shapes: SHAPES, mark: MARK, word: WORD};
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', function () { scan(); });
  else scan();
})();
