# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later

"""RGL Shadow Engine v0.4 BETA — IngeTrazo 0.6.5.1.
Install in the user extensions folder; select RGL Shadow Engine.
Uses native Depth32F Normal, Medium and Fine FBOs; billboard maps remain packed. This is an active-view-only test.
Two-pass raster export and document/context lifecycle cleanup (experimental).
No installation files or document geometry are written.
Restore pre-test state: viewport._jdg_triple_restore()
"""
import re
import dis
from pathlib import Path


def dual_fragment(source):
    """Patch exact known GLSL functions; abort on a changed source layout."""
    def once(src, old, new):
        if src.count(old) != 1:
            raise RuntimeError("Unrecognized basic.frag: " + old[:80])
        return src.replace(old, new, 1)

    source = once(source, "uniform vec2 u_shadow_world;", """uniform vec2 u_shadow_world;
uniform int u_jdg_global_enable;
uniform sampler2D u_jdg_global_map;
uniform mat4 u_jdg_global_vp;
uniform float u_jdg_global_bias;
uniform vec2 u_jdg_global_world;""")
    a = source.index("float soft_shadow_light(")
    b = source.index("float map_light_at(", a)
    segment = source[a:b]
    segment = once(segment, "vec2 texel) {", "vec2 texel, vec2 jdg_world_size) {")
    segment = segment.replace("u_shadow_world", "jdg_world_size")
    source = source[:a] + segment + source[b:]
    a = source.index("float map_light_at(")
    b = source.index("float map_light(", a)
    segment = source[a:b]
    segment = once(segment, "float map_light_at(sampler2D m, vec3 world) {",
                   "float map_light_with(sampler2D m, vec3 world, mat4 jdg_vp, float jdg_bias, vec2 jdg_world_size) {")
    segment = segment.replace("u_light_vp", "jdg_vp").replace("u_shadow_bias", "jdg_bias")
    segment = once(segment, "soft_shadow_light(m, uvz, grad, bias, texel)",
                   "soft_shadow_light(m, uvz, grad, bias, texel, jdg_world_size)")
    source = source[:a] + segment + """float map_light_at(sampler2D m, vec3 world) {
    return map_light_with(m, world, u_light_vp, u_shadow_bias, u_shadow_world);
}

""" + source[b:]
    old = """    float lit = map_light_at(u_shadow_map, world);
    if (u_fig_shadow_enable == 1) {
        lit = min(lit, map_light_at(u_fig_shadow_map, world));
    }
    return lit;"""
    new = """    float lit = map_light_at(u_shadow_map, world);
    if (u_fig_shadow_enable == 1) {
        lit = min(lit, map_light_at(u_fig_shadow_map, world));
    }
    // Only branch on a uniform; both maps see the same screen derivatives.
    if (u_jdg_global_enable == 1) {
        float global_lit = map_light_with(u_jdg_global_map, world,
            u_jdg_global_vp, u_jdg_global_bias, u_jdg_global_world);
        vec4 lp = u_light_vp * vec4(world, 1.0);
        vec3 uvz = lp.xyz / lp.w * 0.5 + 0.5;
        float edge = min(min(uvz.x, 1.0 - uvz.x),
                         min(uvz.y, 1.0 - uvz.y));
        float texel = 1.0 / float(textureSize(u_shadow_map, 0).x);
        // Blend across a narrow overlap, not at an abrupt texture boundary.
        float weight = smoothstep(2.0 * texel, 8.0 * texel, edge);
        if (uvz.z < 0.0 || uvz.z >= 1.0) weight = 0.0;
        lit = mix(global_lit, lit, weight);
    }
    return lit;"""
    source = once(source, old, new)
    source = once(source, "uniform vec2 u_jdg_global_world;", """uniform vec2 u_jdg_global_world;
uniform int u_jdg_medium_enable;
uniform sampler2D u_jdg_medium_map;
uniform mat4 u_jdg_medium_vp;
uniform float u_jdg_medium_bias;
uniform vec2 u_jdg_medium_world;""")
    source = once(source, "        lit = mix(global_lit, lit, weight);", """        if (u_jdg_medium_enable == 1) {
            float mid_lit = map_light_with(u_jdg_medium_map, world,
                u_jdg_medium_vp, u_jdg_medium_bias, u_jdg_medium_world);
            vec4 mp = u_jdg_medium_vp * vec4(world, 1.0);
            vec3 muv = mp.xyz / mp.w * 0.5 + 0.5;
            float medge = min(min(muv.x, 1.0 - muv.x),
                              min(muv.y, 1.0 - muv.y));
            float mt = 1.0 / float(textureSize(u_jdg_medium_map, 0).x);
            float mw = smoothstep(2.0 * mt, 8.0 * mt, medge);
            if (muv.z < 0.0 || muv.z >= 1.0) mw = 0.0;
            global_lit = mix(global_lit, mid_lit, mw);
        }
        lit = mix(global_lit, lit, weight);""")
    # Only Medium reads a native floating-point depth texture.
    source = once(source, "float shadow_depth(sampler2D m, vec2 uv) {",
                  "float shadow_depth(sampler2D m, vec2 uv, bool jdg_raw) {\n    if (jdg_raw) return texture(m, uv).r;")
    source = once(source, "vec2 texel, vec2 jdg_world_size) {",
                  "vec2 texel, vec2 jdg_world_size, bool jdg_raw) {")
    source = once(source, "float jdg_bias, vec2 jdg_world_size) {",
                  "float jdg_bias, vec2 jdg_world_size, bool jdg_raw) {")
    if source.count("shadow_depth(m, uvz.xy + off)") != 2:
        raise RuntimeError("Unrecognized soft shadow depth sampling")
    source = source.replace("shadow_depth(m, uvz.xy + off)", "shadow_depth(m, uvz.xy + off, jdg_raw)")
    source = once(source, "shadow_depth(m, uv)", "shadow_depth(m, uv, jdg_raw)")
    source = once(source, "soft_shadow_light(m, uvz, grad, bias, texel, jdg_world_size)",
                  "soft_shadow_light(m, uvz, grad, bias, texel, jdg_world_size, jdg_raw)")
    source = once(source, "u_light_vp, u_shadow_bias, u_shadow_world);",
                  "u_light_vp, u_shadow_bias, u_shadow_world, false);")
    source = once(source, "u_jdg_global_vp, u_jdg_global_bias, u_jdg_global_world);",
                  "u_jdg_global_vp, u_jdg_global_bias, u_jdg_global_world, false);")
    source = once(source, "u_jdg_medium_vp, u_jdg_medium_bias, u_jdg_medium_world);",
                  "u_jdg_medium_vp, u_jdg_medium_bias, u_jdg_medium_world, true);")
    source = once(source, "uniform vec2 u_jdg_medium_world;",
                  "uniform vec2 u_jdg_medium_world;\nuniform int u_jdg_main_raw;\nuniform int u_jdg_global_raw;\nuniform int u_jdg_medium_raw;")
    source = once(source, "float lit = map_light_at(u_shadow_map, world);",
                  "float lit = map_light_with(u_shadow_map, world, u_light_vp, u_shadow_bias, u_shadow_world, u_jdg_main_raw == 1);")
    source = once(source, "u_jdg_global_vp, u_jdg_global_bias, u_jdg_global_world, false);",
                  "u_jdg_global_vp, u_jdg_global_bias, u_jdg_global_world, u_jdg_global_raw == 1);")
    source = once(source, "u_jdg_medium_vp, u_jdg_medium_bias, u_jdg_medium_world, true);",
                  "u_jdg_medium_vp, u_jdg_medium_bias, u_jdg_medium_world, u_jdg_medium_raw == 1);")
    return source


def depth_fragment(source):
    old = """    vec3 e = fract(vec3(1.0, 255.0, 65025.0) * d);
    e.xy -= e.yz * (1.0 / 255.0);
    fragColor = vec4(e, 1.0);"""
    if source.count(old) != 1:
        raise RuntimeError("Unrecognized depth.frag")
    # The bias now participates in the depth test as well as in the stored value.
    return source.replace(old, "    gl_FragDepth = d;", 1)


def depth_locations(v, old, new, source):
    scalar = {"_loc_d_mvp": "u_mvp", "_loc_d_clip_count": "u_clip_count",
              "_loc_d_use_tex": "u_use_texture", "_loc_d_tex": "u_tex",
              "_loc_d_bias_const": "u_bias_const", "_loc_d_bias_slope_max": "u_bias_slope_max",
              "_loc_d_cast_dither": "u_cast_dither", "_loc_d_cast_opacity": "u_cast_opacity"}
    result = {}
    for attr, uniform in scalar.items():
        before, after = old.uniformLocation(uniform), new.uniformLocation(uniform)
        if getattr(v, attr) != before or (before >= 0 and after < 0):
            raise RuntimeError("Depth uniform mismatch: " + attr)
        result[attr] = after
    mapping = {}
    for name, arr in re.findall(r"\buniform\s+\w+\s+(\w+)\s*(\[[^\]]+\])?", source):
        names = [name]
        if arr:
            count = int(arr[1:-1]) if arr[1:-1].isdigit() else 64
            names += [f"{name}[{i}]" for i in range(min(count, 128))]
        for n in names:
            before, after = old.uniformLocation(n), new.uniformLocation(n)
            if before >= 0 and after >= 0:
                mapping[before] = after
    original = v._loc_d_clip_planes
    result["_loc_d_clip_planes"] = type(original)(-1 if x < 0 else mapping[x] for x in original)
    for attr in re.findall(r"\bin\s+\w+\s+(\w+)\s*;", source):
        if old.attributeLocation(attr) != new.attributeLocation(attr):
            raise RuntimeError("Depth vertex attribute mismatch: " + attr)
    return result


# Exact scalar locations reported from IngeTrazo 0.6.5.1 initializeGL.
DIRECT = {
    "_loc_mvp": "u_mvp", "_loc_color": "u_color",
    "_loc_back_color": "u_back_color", "_loc_fade": "u_fade",
    "_loc_fade_color": "u_fade_color", "_loc_fog_enable": "u_fog_enable",
    "_loc_fog_eye": "u_fog_eye", "_loc_fog_forward": "u_fog_forward",
    "_loc_fog_radial": "u_fog_radial", "_loc_fog_color": "u_fog_color",
    "_loc_fog_start": "u_fog_start", "_loc_fog_end": "u_fog_end",
    "_loc_use_tex": "u_use_texture", "_loc_tex": "u_tex",
    "_loc_use_vcolor": "u_use_vcolor", "_loc_opacity": "u_opacity",
    "_loc_material_opaque": "u_material_opaque", "_loc_xray_opacity": "u_xray_opacity",
    "_loc_hard_cutout": "u_hard_cutout", "_loc_shade": "u_shade",
    "_loc_reshade": "u_reshade", "_loc_back_shade": "u_back_shade",
    "_loc_light_mode": "u_light_mode", "_loc_view_dir": "u_view_dir",
    "_loc_color_baked": "u_color_baked", "_loc_clip_count": "u_clip_count",
    "_loc_shadow_enable": "u_shadow_enable", "_loc_shadow_map": "u_shadow_map",
    "_loc_light_vp": "u_light_vp", "_loc_fig_shadow_map": "u_fig_shadow_map",
    "_loc_fig_shadow_enable": "u_fig_shadow_enable", "_loc_shadow_dark": "u_shadow_dark",
    "_loc_shadow_bias": "u_shadow_bias", "_loc_shadow_soft": "u_shadow_soft",
    "_loc_shadow_world": "u_shadow_world", "_loc_sun_dir": "u_sun_dir",
    "_loc_shadow_overlay": "u_shadow_overlay", "_loc_stipple": "u_stipple",
    "_loc_viewport_px": "u_viewport_px", "_loc_dash_px": "u_dash_px",
}
ARRAYS = ("_loc_inst", "_loc_clip_planes", "_loc_shadow_look")
ATTRS = {"_loc_pos": "a_pos", "_loc_uv": "a_uv", "_loc_vcolor": "a_color"}


def remapped_locations(v, old, new, source):
    """Recalculate main shader uniform caches, never touch depth locations."""
    mapping = {}
    for name, array in re.findall(r"\buniform\s+\w+\s+(\w+)\s*(\[[^\]]+\])?", source):
        names = [name]
        if array:
            n = array[1:-1].strip()
            count = min(int(n), 128) if n.isdigit() else 64
            names += [f"{name}[{i}]" for i in range(count)]
        for uniform in names:
            a, b = old.uniformLocation(uniform), new.uniformLocation(uniform)
            if a >= 0 and b >= 0:
                if a in mapping and mapping[a] != b:
                    raise RuntimeError("Ambiguous uniform location: " + uniform)
                mapping[a] = b

    def translate(value):
        if isinstance(value, int):
            if value == -1:
                return -1
            if value not in mapping:
                raise RuntimeError("Unmapped uniform location: " + str(value))
            return mapping[value]
        if isinstance(value, list):
            return [translate(x) for x in value]
        if isinstance(value, tuple):
            return tuple(translate(x) for x in value)
        if isinstance(value, dict):
            return {key: translate(x) for key, x in value.items()}
        raise RuntimeError("Unsupported cached location type: " + type(value).__name__)

    changed = {}
    for field, uniform in DIRECT.items():
        previous = getattr(v, field)
        if previous != old.uniformLocation(uniform):
            raise RuntimeError("Current shader location cache differs: " + field + ". Restart and select Standard first.")
        loc = new.uniformLocation(uniform)
        if previous >= 0 and loc < 0:
            raise RuntimeError("Missing uniform: " + uniform)
        changed[field] = loc
    for field, attr in ATTRS.items():
        if getattr(v, field) != old.attributeLocation(attr) or old.attributeLocation(attr) != new.attributeLocation(attr):
            raise RuntimeError("Vertex attribute mismatch: " + attr)
    # Also check any additional declared vertex attributes.
    for attr in re.findall(r"\bin\s+\w+\s+(a_\w+)\s*;", source):
        if old.attributeLocation(attr) != new.attributeLocation(attr):
            raise RuntimeError("Vertex attribute mismatch: " + attr)
    instructions = list(dis.get_instructions(v.initializeGL))
    for field in ARRAYS:
        # Instancing can cache vertex attribute locations rather than uniforms.
        # Check the host's actual initialization bytecode instead of assuming.
        end = next((i for i, x in enumerate(instructions)
                    if x.opname == "STORE_ATTR" and x.argval == field), None)
        if end is None:
            raise RuntimeError("Cannot identify cached field: " + field)
        lookups = [x.argval for x in instructions[max(0, end-100):end]
                   if x.argval in ("attributeLocation", "uniformLocation")]
        if not lookups:
            raise RuntimeError("Cannot identify cached location kind: " + field)
        if lookups[-1] == "attributeLocation":
            # All declared a_* attributes have been compared above.
            continue
        changed[field] = translate(getattr(v, field))
    return changed


def install(v):
    from views.viewport import shadows as sh
    from PySide6.QtOpenGL import QOpenGLShader, QOpenGLShaderProgram
    from PySide6.QtGui import QOpenGLContext, QMatrix4x4, QVector2D

    if getattr(v, "_jdg_dual_restore", None):
        raise RuntimeError("Disable the old Dual/Triple engine first, or restart IngeTrazo.")
    if not isinstance(v, sh.ShadowMixin) or not v.isValid():
        raise RuntimeError("No compatible active OpenGL viewport")
    directory = Path(sh.__file__).parents[2] / "resources" / "shaders"
    vertex = (directory / "basic.vert").read_text(encoding="utf-8")
    fragment = (directory / "basic.frag").read_text(encoding="utf-8")
    patched = dual_fragment(fragment)
    old_program = v._program
    v.makeCurrent()
    candidate = raw_depth = None
    try:
        if QOpenGLContext.currentContext() != v.context():
            raise RuntimeError("Cannot activate viewport OpenGL context")
        candidate = QOpenGLShaderProgram(v)
        if not (candidate.addShaderFromSourceFile(QOpenGLShader.Vertex, str(directory / "basic.vert"))
                and candidate.addShaderFromSourceCode(QOpenGLShader.Fragment, patched)
                and candidate.link()):
            raise RuntimeError("Triple shader compile/link failed: " + candidate.log())
        locations = remapped_locations(v, old_program, candidate, vertex + "\n" + fragment)
        extra = {name: candidate.uniformLocation(name) for name in
                 ("u_jdg_global_enable", "u_jdg_global_map", "u_jdg_global_vp",
                  "u_jdg_global_bias", "u_jdg_global_world",
                  "u_jdg_medium_enable", "u_jdg_medium_map", "u_jdg_medium_vp",
                  "u_jdg_medium_bias", "u_jdg_medium_world",
                  "u_jdg_main_raw", "u_jdg_global_raw", "u_jdg_medium_raw")}
        if any(loc < 0 for loc in extra.values()):
            raise RuntimeError("Triple shader uniforms are not active")
        depth_vertex = (directory / "depth.vert").read_text(encoding="utf-8")
        depth_source = (directory / "depth.frag").read_text(encoding="utf-8")
        raw_depth = QOpenGLShaderProgram(v)
        if not (raw_depth.addShaderFromSourceFile(QOpenGLShader.Vertex, str(directory / "depth.vert"))
                and raw_depth.addShaderFromSourceCode(QOpenGLShader.Fragment, depth_fragment(depth_source))
                and raw_depth.link()):
            raise RuntimeError("Depth32F shader compile/link: " + raw_depth.log())
        depth_locs = depth_locations(v, v._depth_program, raw_depth, depth_vertex + "\n" + depth_source)
    except Exception:
        if candidate is not None:
            candidate.deleteLater()
        if raw_depth is not None:
            raw_depth.deleteLater()
        raise
    finally:
        v.doneCurrent()

    fields = {name: getattr(v, name) for name in locations}
    methods = ("_ensure_shadow_map", "_set_soft_shadow_uniforms", "_visible_light_square", "_render_shadow_map", "render_image", "paintGL")
    absent = object()
    old_overrides = {name: vars(v).get(name, absent) for name in methods}
    old_ensure = v._ensure_shadow_map
    old_uniforms = v._set_soft_shadow_uniforms
    old_render = v._render_shadow_map
    old_paint = v.paintGL
    old_render_image = v.render_image
    owner_context = v.context()
    original_sizes = (v._shadow_size, v._SHADOW_MAP_SIZE)

    def render_map(light_vp, fbo=None):
        target = v._shadow_fbo if fbo is None else fbo
        if not isinstance(target, NativeDepthFBO):
            return old_render(light_vp, fbo)
        if not target.isValid():
            raise RuntimeError("Invalid native depth framebuffer")
        old_depth = v._depth_program
        old_locs = {n: getattr(v, n) for n in depth_locs}
        try:
            v._depth_program = raw_depth
            for n, loc in depth_locs.items():
                setattr(v, n, loc)
            return old_render(light_vp, target)
        finally:
            try:
                target.release()
            finally:
                v._depth_program = old_depth
                for n, loc in old_locs.items():
                    setattr(v, n, loc)

    # The unmodified class method avoids nesting an earlier focus experiment.
    base_square = type(v)._visible_light_square
    state = {"focus": 0.45, "middle_focus": 0.75, "active": False,
             "global_fbo": None, "global_vp": None, "medium_vp": None, "medium_key": None,
             "medium_active": False, "medium_fit": None,
             "error": None, "full_fit": None, "full_signature": None, "normal_fit": None,
             "export_running": False, "export_stage": 0, "export_mvp": None,
             "export_fits": None, "last_export": "not tested", "restored": False}

    def invalidate(repaint=True):
        state.update(active=False, global_fbo=None, global_vp=None, medium_vp=None)
        state["full_fit"] = None
        state["medium_fit"] = None
        state["medium_key"] = None
        state["medium_active"] = False
        state["full_signature"] = None
        state["normal_fit"] = None
        v._shadow_fit = None
        v._shadow_key = None
        v._fine_shadow_key = None
        if repaint:
            v.update()

    def signature(mvp, d):
        return (tuple(mvp.data()), tuple(round(float(x), 4) for x in d),
                v.scene.version, id(v.scene.mesh), v._model_preview_epoch())

    def focused(mvp, w, h, d, lo, hi):
        import numpy as np
        read = v._read_scene_depth
        prior = vars(v).get("_read_scene_depth", absent)
        state["full_fit"] = None
        state["medium_fit"] = None
        state["full_signature"] = None
        # One depth-buffer read: compute both the full visible receiver
        # footprint and the near receiver footprint from the same pixels.
        depth = read(w, h)
        if depth is None:
            return None
        def cached(w, h):
            return depth
        def masked(fraction):
            def get_masked(w, h):
                z = depth.copy()
                samples = z[::8, ::8]
                valid = samples[(samples < 1.0) & np.isfinite(samples)]
                if valid.size and fraction < 1.0:
                    cutoff = np.quantile(valid, fraction)
                    z[z > cutoff] = 1.0
                return z
            return get_masked
        try:
            v._read_scene_depth = cached
            full = base_square(v, mvp, w, h, d, lo, hi)
            v._read_scene_depth = masked(state["middle_focus"])
            middle = base_square(v, mvp, w, h, d, lo, hi)
            v._read_scene_depth = masked(state["focus"])
            near = base_square(v, mvp, w, h, d, lo, hi)
            state["full_fit"] = full
            state["medium_fit"] = middle
            state["full_signature"] = signature(mvp, d)
            return near
        finally:
            if prior is absent:
                del v._read_scene_depth
            else:
                v._read_scene_depth = prior

    def export_maps():
        """Render the same three native maps for the export receiver bounds."""
        full, middle, near = state["export_fits"]
        lo, hi = v._shadow_bounds()
        d = v._sun_dir_now()
        normal = v._shadow_fbo
        mid = v._jdg_medium_fbo
        fine = v._fine_shadow_fbo
        if d is None:
            return None
        if not all(isinstance(f, NativeDepthFBO) and f.isValid()
                   for f in (normal, mid, fine)):
            raise RuntimeError("Export requires three valid native maps")
        v._frame_sun = d
        global_vp = v._light_vp(d, lo, hi, full) if full is not None else v._light_vp(d, lo, hi)
        v._shadow_key = v._fine_shadow_key = state["medium_key"] = None
        v._render_shadow_map(global_vp, normal)
        if near is None:
            v._shadow_vp = global_vp
            state["last_export"] = "single fitted map (near fit unavailable)"
            return normal
        medium_vp = None
        if middle is not None:
            medium_vp = v._light_vp(d, lo, hi, middle)
            v._render_shadow_map(medium_vp, mid)
        fine_vp = v._light_vp(d, lo, hi, near)
        v._render_shadow_map(fine_vp, fine)
        v._shadow_vp = fine_vp
        state.update(active=True, global_fbo=normal, global_vp=QMatrix4x4(global_vp),
                     medium_active=medium_vp is not None, medium_vp=medium_vp)
        state["last_export"] = ("triple" if medium_vp is not None else "dual") + " fitted Depth32F"
        return fine

    def ensure(mvp=None):
        state["active"] = False
        state["medium_active"] = False
        state["medium_vp"] = None
        state["global_fbo"] = None
        state["global_vp"] = None
        # Moving camera, export or unavailable fitting: the original global
        # projection remains the safe fallback. Never reuse a crop rendered
        # under a different projection.
        target = None
        fit_valid = False
        if mvp is not None and getattr(v, "_export_size", None) is None:
            try:
                d = v._sun_dir_now()
                if (d is not None
                        and getattr(v, "_shadow_fit", None) is not None
                        and signature(mvp, d) == state["full_signature"]):
                    fit_valid = True
                    target = state["full_fit"]
            except Exception:
                target = None
        if target != state["normal_fit"]:
            v._shadow_key = None
            state["normal_fit"] = target
        if getattr(v, "_export_size", None) is not None:
            if state["export_running"] and mvp is not None:
                if state["export_stage"] == 2 and state["export_fits"] is not None:
                    try:
                        return export_maps()
                    except Exception as exc:
                        state.update(active=False, medium_active=False, global_fbo=None, global_vp=None)
                        state["last_export"] = "fallback: " + str(exc)
                        v._shadow_key = v._fine_shadow_key = None
                elif state["export_stage"] == 1:
                    state["export_mvp"] = QMatrix4x4(mvp)
            return old_ensure(mvp)
        if mvp is None:
            return old_ensure(mvp)
        prior = vars(v).get("_light_vp", absent)
        light = v._light_vp
        def fitted_light(d, lo, hi, square=None):
            if square is None:
                if target is not None:
                    return light(d, lo, hi, target)
                return light(d, lo, hi)
            return light(d, lo, hi, square)
        try:
            # Both invocations must use the same normal projection, even
            # when the second falls back to the Normal FBO instead of Fine.
            if target is not None:
                v._light_vp = fitted_light
            global_fbo = old_ensure(None)
            global_vp = QMatrix4x4(v._shadow_vp) if global_fbo is not None and v._shadow_vp is not None else None
            main = old_ensure(mvp)
            if (global_fbo is not None and global_vp is not None
                    and main is getattr(v, "_fine_shadow_fbo", None)
                    and main is not None and main is not global_fbo):
                state.update(active=True, global_fbo=global_fbo, global_vp=global_vp, error=None)
                mid_fbo = getattr(v, "_jdg_medium_fbo", None)
                mid_fit = state["medium_fit"] if fit_valid else None
                if mid_fbo is not None and mid_fit is not None:
                    fine_vp = v._shadow_vp
                    try:
                        lo, hi = v._shadow_bounds()
                        middle_vp = light(v._sun_dir_now(), lo, hi, mid_fit)
                        mid_key = (v._shadow_key, mid_fit, mid_fbo.width(), mid_fbo.texture())
                        if state["medium_key"] != mid_key:
                            v._render_shadow_map(middle_vp, mid_fbo)
                            state["medium_key"] = mid_key
                        state["medium_vp"] = QMatrix4x4(middle_vp)
                        state["medium_active"] = True
                    except Exception as exc:
                        state["medium_key"] = None
                        state["error"] = "Medium: " + str(exc)
                    finally:
                        v._shadow_vp = fine_vp
            return main
        except Exception as exc:
            state["error"] = str(exc)
            v._shadow_key = None
            state["normal_fit"] = None
        finally:
            if target is not None:
                if prior is absent:
                    vars(v).pop("_light_vp", None)
                else:
                    v._light_vp = prior
        return old_ensure(mvp)

    def uniforms():
        old_uniforms()
        prog = v._program
        if prog is not candidate:
            return
        prog.setUniformValue(extra["u_jdg_main_raw"], int(isinstance(getattr(v, "_frame_shadow", None), NativeDepthFBO)))
        prog.setUniformValue(extra["u_jdg_global_raw"], 0)
        prog.setUniformValue(extra["u_jdg_medium_raw"], 0)
        prog.setUniformValue(extra["u_jdg_global_enable"], 0)
        prog.setUniformValue(extra["u_jdg_global_map"], 3)
        prog.setUniformValue(extra["u_jdg_medium_enable"], 0)
        prog.setUniformValue(extra["u_jdg_medium_map"], 4)
        if not state["active"]:
            return
        try:
            fbo, matrix = state["global_fbo"], state["global_vp"]
            prog.setUniformValue(extra["u_jdg_global_raw"], int(isinstance(fbo, NativeDepthFBO)))
            across, depth = v._shadow_footprint(matrix)
            bias = v._shadow_biases(matrix, fbo.width())[2]
            v._gl.glActiveTexture(0x84C3)  # GL_TEXTURE3
            try:
                v._gl.glBindTexture(0x0DE1, fbo.texture())  # GL_TEXTURE_2D
            finally:
                v._gl.glActiveTexture(0x84C0)  # GL_TEXTURE0
            prog.setUniformValue(extra["u_jdg_global_vp"], matrix)
            prog.setUniformValue1f(extra["u_jdg_global_bias"], bias)
            prog.setUniformValue(extra["u_jdg_global_world"], QVector2D(across, depth))
            prog.setUniformValue(extra["u_jdg_global_enable"], 1)
            if state["medium_active"]:
                mid_fbo = v._jdg_medium_fbo
                prog.setUniformValue(extra["u_jdg_medium_raw"], int(isinstance(mid_fbo, NativeDepthFBO)))
                matrix = state["medium_vp"]
                across, depth = v._shadow_footprint(matrix)
                bias = v._shadow_biases(matrix, mid_fbo.width())[2]
                v._gl.glActiveTexture(0x84C4)  # GL_TEXTURE4
                try:
                    v._gl.glBindTexture(0x0DE1, mid_fbo.texture())
                finally:
                    v._gl.glActiveTexture(0x84C0)
                prog.setUniformValue(extra["u_jdg_medium_vp"], matrix)
                prog.setUniformValue1f(extra["u_jdg_medium_bias"], bias)
                prog.setUniformValue(extra["u_jdg_medium_world"], QVector2D(across, depth))
                prog.setUniformValue(extra["u_jdg_medium_enable"], 1)
        except Exception as exc:
            state["error"] = str(exc)
            state["medium_active"] = False
            prog.setUniformValue(extra["u_jdg_medium_enable"], 0)
            state["active"] = False
            prog.setUniformValue(extra["u_jdg_global_enable"], 0)

    def paint_export():
        if not state["export_running"] or getattr(v, "_export_size", None) is None:
            return old_paint()
        if state["export_stage"] != 0:
            return old_paint()
        state["export_stage"] = 1
        state["export_mvp"] = None
        v._shadow_key = None
        v._frame_cache = None
        result = old_paint()
        mvp = state["export_mvp"]
        scene_fbo = getattr(v, "_scene_fbo", None)
        if mvp is None or scene_fbo is None or getattr(v, "_frame_shadow", None) is None:
            state["last_export"] = "no shadow pass / no captured projection"
            return result
        w, h = scene_fbo.width(), scene_fbo.height()
        try:
            d = v._sun_dir_now()
            if d is None:
                state["last_export"] = "sun disabled"
                return result
            lo, hi = v._shadow_bounds()
            near = focused(mvp, w, h, d, lo, hi)
            full, middle = state["full_fit"], state["medium_fit"]
            if full is None or near is None:
                state["last_export"] = "fallback: receiver fit unavailable"
                return result
            state["export_fits"] = (full, middle, near)
        except Exception as exc:
            state["last_export"] = "fallback: depth read / fit: " + str(exc)
            return result
        finally:
            scene_fbo.bind()
            v._gl.glViewport(0, 0, w, h)
        state["export_stage"] = 2
        # The next paint must not just restore the first pass's cached image.
        v._frame_cache = None
        v._frame_cache_prev_mvp = None
        state["last_export"] = "second pass not reached"
        try:
            return old_paint()
        except Exception as exc:
            state["last_export"] = "fallback: second paint: " + str(exc)
            state["export_stage"] = 1
            v._shadow_key = v._fine_shadow_key = None
            v._frame_cache = None
            scene_fbo.bind()
            v._gl.glViewport(0, 0, w, h)
            return old_paint()

    def render_image(width_px, height_px=None, overlays=True, annotations_only=False,
                     sharp_shadows=False, transparent=False, crop_to_frame=False,
                     defined_shadows=False):
        # Preserve the host's defined-shadow overlay and annotation-only paths.
        # Reuse native maps rather than allocating a temporary packed map.
        args = (width_px, height_px, overlays, annotations_only, False,
                transparent, crop_to_frame, defined_shadows)
        if state["export_running"]:
            return old_render_image(*args)
        if annotations_only or defined_shadows:
            state["last_export"] = "host annotations / defined shadows"
            try:
                return old_render_image(*args)
            finally:
                invalidate()
        state.update(export_running=True, export_stage=0, export_fits=None,
                     last_export="started")
        try:
            return old_render_image(*args)
        finally:
            state.update(export_running=False, export_stage=0,
                         export_fits=None, export_mvp=None)
            # The maps now contain the export projections, not the live view.
            v._frame_cache = None
            invalidate()

    def set_focus(near, middle):
        near, middle = float(near), float(middle)
        if not 0.25 <= near < middle <= 1.0:
            raise ValueError("Focus: 25% <= Near < Medium <= 100%")
        state["focus"], state["middle_focus"] = near, middle
        invalidate()
        print("RGL focus:", near, middle)

    def status():
        print("RGL triple active:", state["active"] and state["medium_active"],
              "| dual fallback:", state["active"], "| focus:", state["focus"], state["middle_focus"])
        if state["medium_active"]:
            print("Medium map:", buffer_type(v._jdg_medium_fbo), v._jdg_medium_fbo.size(), "footprint:", v._shadow_footprint(state["medium_vp"]))
        print("Global projection:", "visible receivers" if state["normal_fit"] is not None else "whole model fallback")
        if state["global_fbo"] is not None:
            print("Global map:", buffer_type(state["global_fbo"]), state["global_fbo"].size(), "footprint:", v._shadow_footprint(state["global_vp"]))
        if v._shadow_vp is not None:
            print("Active footprint:", v._shadow_footprint(v._shadow_vp))
        if getattr(v, "_fine_shadow_fbo", None) is not None:
            print("Fine map:", buffer_type(v._fine_shadow_fbo), v._fine_shadow_fbo.size())
        print("Last export:", state["last_export"])
        if state["error"]:
            print("Diagnostic error:", state["error"])

    def restore(repaint=True):
        if state["restored"]:
            return
        # Do not drop ownership records before successful GL deletion.
        ctx = v.context()
        was_current = QOpenGLContext.currentContext() == ctx
        if not was_current:
            v.makeCurrent()
        try:
            if ctx != owner_context or QOpenGLContext.currentContext() != ctx:
                raise RuntimeError("Cannot activate owning context for RGL cleanup")
            owned = list(getattr(v, "_jdg_native_buffers", ()))
            for name in ("_shadow_fbo", "_fine_shadow_fbo", "_jdg_medium_fbo"):
                item = getattr(v, name, None)
                if isinstance(item, NativeDepthFBO) and item not in owned:
                    owned.append(item)
            for item in owned:
                if item.lib.wglGetCurrentContext() != item.context_handle:
                    raise RuntimeError("Wrong native context during RGL cleanup")
            for item in owned:
                item.dispose()
            state["restored"] = True
            for name in ("_shadow_fbo", "_fine_shadow_fbo", "_jdg_medium_fbo", "_frame_shadow"):
                if isinstance(getattr(v, name, None), NativeDepthFBO):
                    setattr(v, name, None)
            vars(v).pop("_jdg_native_buffers", None)
            v._program = old_program
            for name, value in fields.items():
                setattr(v, name, value)
            for name, prior in old_overrides.items():
                if prior is absent:
                    vars(v).pop(name, None)
                else:
                    setattr(v, name, prior)
            for name in ("_jdg_dual_restore", "_jdg_dual_status", "_jdg_dual_focus",
                         "_jdg_triple_status", "_jdg_triple_restore", "_jdg_triple_focus",
                         "_jdg_full_depth", "_jdg_v04"):
                vars(v).pop(name, None)
            v._shadow_size, v._SHADOW_MAP_SIZE = original_sizes
            try:
                owner_context.aboutToBeDestroyed.disconnect(cleanup_context)
            except (RuntimeError, TypeError):
                pass
            candidate.deleteLater()
            raw_depth.deleteLater()
            invalidate(repaint=False)
        finally:
            if not was_current:
                v.doneCurrent()
        if repaint:
            v.update()
        print("RGL Shadow Engine restored; released %d native depth maps." % len(owned))

    def cleanup_context():
        try:
            restore(repaint=False)
        except Exception as exc:
            print("RGL context cleanup:", exc)

    # Commit only after all shader checks succeed.
    v._program = candidate
    for name, loc in locations.items():
        setattr(v, name, loc)
    v._render_shadow_map = render_map
    v._ensure_shadow_map = ensure
    v._set_soft_shadow_uniforms = uniforms
    v._visible_light_square = focused
    v.render_image = render_image
    v.paintGL = paint_export
    v._jdg_dual_restore = restore
    v._jdg_dual_status = status
    v._jdg_dual_focus = set_focus
    v._jdg_triple_status = status
    v._jdg_triple_restore = restore
    v._jdg_triple_focus = set_focus
    v._jdg_full_depth = True
    v._jdg_v04 = True
    try:
        owner_context.aboutToBeDestroyed.connect(cleanup_context)
        install_retire_hook(v.window())
    except Exception:
        restore(repaint=False)
        raise
    invalidate()
    print("RGL Shadow Engine v0.4 BETA installed.")
    print("Orbit the camera, wait for Fine, then run viewport._jdg_triple_status().")
    print("Restore: viewport._jdg_triple_restore()")




def install_retire_hook(win):
    """Release only the document actually being retired, not the active tab."""
    if getattr(win, "_jdg_v04_retire_hook", False):
        return
    original = getattr(win, "_retire_document", None)
    if not callable(original):
        print("RGL: no retire hook; context cleanup remains active.")
        return

    def retire(*args, **kwargs):
        seen = set()
        for doc in (*args, *kwargs.values()):
            # IngeTrazo document objects expose their own viewport.
            view = doc if getattr(doc, "_jdg_v04", False) else getattr(doc, "viewport", None)
            if callable(view) and not getattr(view, "_jdg_v04", False):
                # Only use a directly supplied viewport object, not arbitrary callbacks.
                continue
            if view is None or id(view) in seen:
                continue
            seen.add(id(view))
            if getattr(view, "_jdg_v04", False):
                try:
                    view._jdg_triple_restore(repaint=False)
                except Exception as exc:
                    print("RGL document cleanup:", exc)
        return original(*args, **kwargs)

    win._retire_document = retire
    win._jdg_v04_retire_hook = True


# Extension UI. No auto-activation; each viewport is explicitly configured.
from tools.base import Tool
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QLabel, QComboBox, QSpinBox,
    QDialogButtonBox, QPushButton, QMessageBox
)

SIZES = (2048, 4096, 8192, 12288, 16384)


def gpu_limit():
    """Desktop OpenGL limit on Windows; FBO validation is always done."""
    try:
        import ctypes
        gl = ctypes.WinDLL("opengl32.dll")
        get_int = gl.glGetIntegerv
        get_int.argtypes = (ctypes.c_uint, ctypes.POINTER(ctypes.c_int))
        get_int.restype = None
        values = []
        for token in (0x0D33, 0x84E8):
            result = ctypes.c_int(0)
            get_int(token, ctypes.byref(result))
            if result.value > 0:
                values.append(result.value)
        return min(values) if len(values) == 2 else None
    except (AttributeError, OSError, ImportError):
        return None


def fbo_size(fbo):
    return (fbo.width(), fbo.height()) if fbo is not None else None


class NativeDepthFBO:
    """Native WGL depth texture, matching the Qt FBO interface used by the renderer."""
    def __init__(self, size):
        import ctypes as C
        self.C = C
        self.n = int(size)
        self.tex, self.fbo = C.c_uint(0), C.c_uint(0)
        self.api = {}
        self.lib = lib = C.WinDLL("opengl32.dll")
        U, I, P = C.c_uint, C.c_int, C.c_void_p
        current = lib.wglGetCurrentContext
        current.argtypes = ()
        current.restype = P
        self.context_handle = current()
        if not self.context_handle:
            raise RuntimeError("No native WGL context")
        get_proc = lib.wglGetProcAddress
        get_proc.argtypes = (C.c_char_p,)
        get_proc.restype = P
        def bind(name, args, result=None):
            try:
                func = getattr(lib, name)
                func.argtypes = args
                func.restype = result
            except AttributeError:
                address = get_proc(name.encode("ascii"))
                if address in (None, 0, 1, 2, 3, P(-1).value):
                    raise RuntimeError("OpenGL function unavailable: " + name)
                func = C.WINFUNCTYPE(result, *args)(address)
            self.api[name] = func
        bind("glGetIntegerv", (U, C.POINTER(I)))
        bind("glGenTextures", (I, C.POINTER(U)))
        bind("glDeleteTextures", (I, C.POINTER(U)))
        bind("glBindTexture", (U, U))
        bind("glTexImage2D", (U, I, I, I, I, I, U, U, P))
        bind("glTexParameteri", (U, U, I))
        bind("glGenFramebuffers", (I, C.POINTER(U)))
        bind("glDeleteFramebuffers", (I, C.POINTER(U)))
        bind("glBindFramebuffer", (U, U))
        bind("glFramebufferTexture2D", (U, U, U, U, I))
        bind("glCheckFramebufferStatus", (U,), U)
        bind("glDrawBuffer", (U,))
        bind("glReadBuffer", (U,))
        self.previous = None
        saved = (self.get(0x8069), self.get(0x8CA6), self.get(0x8CAA))
        try:
            if self.n > self.get(0x0D33):
                raise RuntimeError("Depth32F exceeds the texture limit")
            self.api["glGenTextures"](1, C.byref(self.tex))
            self.api["glBindTexture"](0x0DE1, self.tex.value)
            for pname, value in ((0x2801, 0x2600), (0x2800, 0x2600),
                                 (0x2802, 0x812F), (0x2803, 0x812F)):
                self.api["glTexParameteri"](0x0DE1, pname, value)
            self.api["glTexImage2D"](0x0DE1, 0, 0x8CAC, self.n, self.n, 0, 0x1902, 0x1406, None)
            self.api["glGenFramebuffers"](1, C.byref(self.fbo))
            if not self.tex.value or not self.fbo.value:
                raise RuntimeError("Depth32F allocation failed")
            self.api["glBindFramebuffer"](0x8D40, self.fbo.value)
            self.api["glFramebufferTexture2D"](0x8D40, 0x8D00, 0x0DE1, self.tex.value, 0)
            self.api["glDrawBuffer"](0)
            self.api["glReadBuffer"](0)
            check = self.api["glCheckFramebufferStatus"](0x8D40)
            if check != 0x8CD5:
                raise RuntimeError("Depth32F FBO incomplete: " + hex(check))
        except Exception:
            self.dispose()
            raise
        finally:
            self.api["glBindFramebuffer"](0x8CA9, saved[1])
            self.api["glBindFramebuffer"](0x8CA8, saved[2])
            self.api["glBindTexture"](0x0DE1, saved[0])

    def get(self, token):
        result = self.C.c_int()
        self.api["glGetIntegerv"](token, self.C.byref(result))
        return result.value

    def width(self):
        return self.n

    def height(self):
        return self.n

    def size(self):
        from PySide6.QtCore import QSize
        return QSize(self.n, self.n)

    def texture(self):
        return self.tex.value

    def handle(self):
        return self.fbo.value

    def isValid(self):
        return bool(self.fbo.value and self.tex.value)

    def bind(self):
        if self.lib.wglGetCurrentContext() != self.context_handle:
            raise RuntimeError("Depth32F framebuffer belongs to a different context")
        self.previous = (self.get(0x8CA6), self.get(0x8CAA))
        self.api["glBindFramebuffer"](0x8D40, self.fbo.value)
        return True

    def release(self):
        if self.previous is not None:
            self.api["glBindFramebuffer"](0x8CA9, self.previous[0])
            self.api["glBindFramebuffer"](0x8CA8, self.previous[1])
            self.previous = None
        return True

    def dispose(self):
        # Explicit disposal only under the owning context.
        if self.lib.wglGetCurrentContext() != self.context_handle:
            return
        if self.fbo.value:
            self.api["glDeleteFramebuffers"](1, self.C.byref(self.fbo))
            self.fbo.value = 0
        if self.tex.value:
            self.api["glDeleteTextures"](1, self.C.byref(self.tex))
            self.tex.value = 0


def buffer_type(fbo):
    return "DEPTH32F" if isinstance(fbo, NativeDepthFBO) else "PACKED"


def resize_maps(v, normal_size, medium_size, fine_size):
    """Allocate all three raw maps; commit only if every new FBO is valid."""
    from PySide6.QtGui import QOpenGLContext
    sizes = (normal_size, medium_size, fine_size)
    if any(size not in SIZES for size in sizes):
        raise ValueError("Unsupported shadow-map resolution")
    if not v.isValid() or v.context() is None:
        raise RuntimeError("OpenGL viewport not ready")
    names = ("_shadow_fbo", "_jdg_medium_fbo", "_fine_shadow_fbo")
    old = [getattr(v, n, None) for n in names]
    owned = list(getattr(v, "_jdg_native_buffers", ()))
    fresh, allocated = [], []
    committed = False
    v.makeCurrent()
    try:
        if QOpenGLContext.currentContext() != v.context():
            raise RuntimeError("Cannot activate viewport OpenGL context")
        for current, size in zip(old, sizes):
            if (isinstance(current, NativeDepthFBO)
                    and current.isValid() and current.width() == size
                    and current.lib.wglGetCurrentContext() == current.context_handle):
                fresh.append(current)
                continue
            result = NativeDepthFBO(size)
            allocated.append(result)
            fresh.append(result)
        v._shadow_size = normal_size
        v._SHADOW_MAP_SIZE = fine_size
        for name, buffer in zip(names, fresh):
            setattr(v, name, buffer)
        v._jdg_native_buffers = list(fresh)
        v._shadow_key = None
        v._fine_shadow_key = None
        v._shadow_fit = None
        committed = True
        for item in owned + [b for b in old if isinstance(b, NativeDepthFBO) and b not in owned]:
            if item not in fresh:
                item.dispose()
        # Drop references to the old Qt FBOs while context is current.
        old.clear()
    finally:
        if not committed:
            for item in allocated:
                item.dispose()
        v.doneCurrent()
    v.update()


def set_triple(v, normal, medium, fine, near_focus, medium_focus):
    if not 0.25 <= near_focus < medium_focus <= 1.0:
        raise ValueError("Near focus must be lower than Medium focus.")
    already = bool(getattr(v, "_jdg_triple_restore", None))
    if already and not getattr(v, "_jdg_v04", False):
        raise RuntimeError("Disable the previous Triple engine or restart IngeTrazo first.")
    if not already:
        install(v)
    try:
        resize_maps(v, normal, medium, fine)
        v._jdg_triple_focus(near_focus, medium_focus)
    except Exception:
        if not already and getattr(v, "_jdg_triple_restore", None):
            v._jdg_triple_restore()
        raise


class JDGTripleShadowEngine(Tool):
    name = "RGL Shadow Engine"
    description = "Three fitted shadow maps for near, middle and distant geometry"
    shortcut = None

    def on_activate(self, viewport):
        settings = QSettings("JDG", "IngeTrazoTripleShadowEngineFullDepth")
        def saved_int(key, default, valid):
            try:
                value = int(settings.value(key, default))
            except (ValueError, TypeError):
                return default
            return value if value in valid else default

        normal = saved_int("normal", 16384, SIZES)
        medium = saved_int("medium", 16384, SIZES)
        fine = saved_int("fine", 16384, SIZES)
        focus = saved_int("focus", 45, range(25, 100))
        mid_focus = saved_int("mediumFocus", 85, range(26, 101))
        if focus >= mid_focus:
            focus, mid_focus = 45, 75
        parent = viewport.window()
        dialog = QDialog(parent)
        dialog.setWindowTitle(self.name)
        dialog.setMinimumWidth(410)
        layout = QVBoxLayout(dialog)
        active = bool(getattr(viewport, "_jdg_v04", False))
        layout.addWidget(QLabel("RGL Shadow Engine v0.4 BETA: " + ("enabled in this view" if active else "disabled")))
        layout.addWidget(QLabel("Normal map — native Depth32F / distant"))
        normal_combo = QComboBox(dialog)
        medium_combo = QComboBox(dialog)
        fine_combo = QComboBox(dialog)
        for size in SIZES:
            label = "%d × %d" % (size, size)
            normal_combo.addItem(label, size)
            medium_combo.addItem(label, size)
            fine_combo.addItem(label, size)
        normal_combo.setCurrentIndex(SIZES.index(normal))
        medium_combo.setCurrentIndex(SIZES.index(medium))
        fine_combo.setCurrentIndex(SIZES.index(fine))
        layout.addWidget(normal_combo)
        layout.addWidget(QLabel("Medium map — native Depth32F (experimental)"))
        layout.addWidget(medium_combo)
        layout.addWidget(QLabel("Fine map — native Depth32F / foreground"))
        layout.addWidget(fine_combo)
        layout.addWidget(QLabel("Near focus — nearest depth samples"))
        focus_box = QSpinBox(dialog)
        focus_box.setRange(25, 99)
        focus_box.setSingleStep(5)
        focus_box.setSuffix(" %")
        focus_box.setValue(focus)
        layout.addWidget(focus_box)
        layout.addWidget(QLabel("Medium focus — wider depth sample coverage"))
        mid_focus_box = QSpinBox(dialog)
        mid_focus_box.setRange(26, 100)
        mid_focus_box.setSingleStep(5)
        mid_focus_box.setSuffix(" %")
        mid_focus_box.setValue(mid_focus)
        layout.addWidget(mid_focus_box)
        estimate = QLabel()
        estimate.setWordWrap(True)
        layout.addWidget(estimate)
        def refresh(*args):
            n, m, f = int(normal_combo.currentData()), int(medium_combo.currentData()), int(fine_combo.currentData())
            gib = 4 * (n*n + m*m + f*f) / (1024 ** 3)
            estimate.setText("Estimated map buffers: %.2f GiB. Reallocation can briefly use additional VRAM." % gib)
        normal_combo.currentIndexChanged.connect(refresh)
        medium_combo.currentIndexChanged.connect(refresh)
        fine_combo.currentIndexChanged.connect(refresh)
        refresh()
        note = QLabel("Experimental: all three maps use Depth32F. Billboard maps remain packed. Uses Standard PCF. Two-pass raster export and automatic document/context cleanup. Disable before using other shadow plugins. Apply manually per viewport.")
        note.setWordWrap(True)
        layout.addWidget(note)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok |
            QDialogButtonBox.StandardButton.Cancel, parent=dialog)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Enable / Apply")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        off = QPushButton("Disable Triple — restore previous shader", dialog)
        off.setEnabled(active)
        off.clicked.connect(lambda: dialog.done(2))
        layout.addWidget(off)
        result = dialog.exec()
        if result == 2:
            try:
                viewport._jdg_triple_restore()
                viewport.flash_status("RGL Shadow Engine: disabled", 4000)
            except Exception as exc:
                QMessageBox.warning(parent, self.name, str(exc))
            return
        if result != QDialog.DialogCode.Accepted:
            return
        normal, medium, fine = (int(c.currentData()) for c in (normal_combo, medium_combo, fine_combo))
        focus, mid_focus = focus_box.value(), mid_focus_box.value()
        try:
            set_triple(viewport, normal, medium, fine, focus / 100.0, mid_focus / 100.0)
        except Exception as exc:
            QMessageBox.warning(parent, self.name, str(exc))
            return
        for key, value in (("normal", normal), ("medium", medium), ("fine", fine), ("focus", focus), ("mediumFocus", mid_focus)):
            settings.setValue(key, value)
        settings.sync()
        viewport.flash_status("RGL Shadow Engine %d / %d / %d, focus %d%% / %d%%. Orbit and settle." % (normal, medium, fine, focus, mid_focus), 5000)

    def on_deactivate(self, viewport):
        pass
