"""CHARACTER CARDS for the Blender stage (owner, 5 Dec 2026: the PC cinematic engine).

Our own characters keep doing what they already do well - acting, walking, gestures, lip-sync to the real voice,
blinking, one look per story - and are drawn frame by frame on TRANSPARENT cards. Blender then stands each card in a
real 3D village (a lit, moving world with depth, wind, water, birds and a moving camera), so the feet stay on the
ground while the camera dollies and pans.

export(spec, out_dir, fps, t1) writes
    out_dir/<cid>/0001.png ...    one RGBA card per frame (the character fills 80 % of the height, feet 5 % above
                                  the bottom edge, the card centred on the character)
    out_dir/track.json           per character: the depth (0 = front), the body height in world units and, per
                                  frame, its x in the world (and a lift for jumps), plus the scene's length
    out_dir/audio.wav            the scene's own sound track (the voices, lip-sync matches it)
"""
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)


def export(spec, out_dir, fps=24, t1=None, card_h=900, log=print):
    import cairo
    from tvtoon import puppet as PP
    from tvtoon import scene as S
    sc = S.Scene(spec)
    dur = float(t1 or sc.duration)
    n = int(round(dur * fps))
    card_w = int(card_h * 0.8)
    os.makedirs(out_dir, exist_ok=True)
    track = {"fps": fps, "frames": n, "seconds": round(dur, 3), "card": [card_w, card_h], "chars": {}}
    for cid in sc.order:
        os.makedirs(os.path.join(out_dir, cid), exist_ok=True)
        pf = sc.perf[cid]
        track["chars"][cid] = {"depth": float(sc.depth.get(cid, 0.0)),
                               "height": round(pf.pp.P["H"] * sc.cscale(cid), 2), "x": [], "lift": []}
    for k in range(n):
        t = k / float(fps)
        breeze = 0.25 * math.sin(t * 1.7) + 0.15 * math.cos(t * 2.9)
        sc.wind = max(0.75, sc._base_wind) + breeze          # (the same wind the scene renderer uses: hair, cloth)
        try:
            PP.SCENE_LIGHT = PP.light_for(sc.world.hour(t) if sc.world is not None else 16.5, sc.look(),
                                          spec.get("location"))
        except Exception:
            PP.SCENE_LIGHT = None
        for cid in sc.order:
            pf = sc.perf[cid]
            st, x = pf.state(t, sc)
            h_full = pf.pp.P["H"] * sc.cscale(cid)
            s = (card_h * 0.80) / h_full
            surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, card_w, card_h)
            ctx = cairo.Context(surf)
            ctx.translate(card_w / 2.0, card_h * 0.95)
            ctx.scale(s, s)
            ctx.translate(-x, -sc.gy(cid))
            try:
                sc._draw_person(ctx, cid, t, None, st=st, x=x, shadow=False)
            except Exception as e:                            # one bad frame never stops the scene
                log(f"  card {cid} frame {k}: {str(e)[:80]}")
            surf.write_to_png(os.path.join(out_dir, cid, f"{k + 1:04d}.png"))
            tr = track["chars"][cid]
            tr["x"].append(round(float(x), 2))
            tr["lift"].append(round(float(st.get("float_y", 0.0)), 2))
        if k % (fps * 5) == 0:
            log(f"  character cards: {k}/{n}")
    try:
        sc.audio_track(os.path.join(out_dir, "audio.wav"))
        track["audio"] = "audio.wav"
    except Exception as e:
        log("  scene sound skipped:", str(e)[:120])
    with open(os.path.join(out_dir, "track.json"), "w", encoding="utf-8") as f:
        json.dump(track, f)
    return track
