#!/usr/bin/env bash
# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  necromancer.sh — full-stack local-AI recovery environment                ║
# ║  "from 0 to a working Claude Code + local model + Beholder MCP stack"      ║
# ╚══════════════════════════════════════════════════════════════════════════╝
#
# The directory this script lives in IS the recovery workspace root. Everything
# is created underneath it, so the repo is fully relocatable: clone it onto a
# bare machine, run it, and you get a working agentic-coding environment back.
#
#   FIRST RUN  (0 → finished env):
#     1. preflight     — verify host tools (git/node/npm/python3/podman|docker)
#     2. dirs          — lay out the workspace tree
#     3. grimoire      — seed the shipped MCP sources (+ proxy) from .beholder/
#                        (skipped on a recovery clone — grimoire ships in git)
#     4. minions       — clone Lemonade (AMD ROCm server) + Claude Code
#     5. mcp-build     — npm ci + tsc-build every Beholder MCP module
#     6. lemonade      — cmake-build + install the coding/embedding models
#     7. database      — private Postgres+pgvector in image/  (NOT the main DBs)
#     8. mcp-config    — generate the .mcp.json wired to the recovery services
#     9. services      — bring up Lemonade + GPU backend (ROCm/Vulkan) + proxy + tray
#    10. desktop       — build the Tauri desktop GUI app (optional)
#    11. necromancer.md— write the full connection/environment breakdown
#    12. launch        — Claude Code in YOLO mode, model + all MCPs ready
#
#   LATER RUNS: the env is detected as built, so it skips 3–6/8 and just
#   (re)starts services + relaunches Claude Code. It becomes the launcher.
#
# Usage:
#   ./necromancer.sh                 # build (first run) OR launch (subsequent; uses last backend)
#   ./necromancer.sh --vulkan        # use Vulkan GPU backend (default; light GPU compute)
#   ./necromancer.sh --rocm          # use AMD ROCm GPU backend (full HIP stack ~3.4 GB)
#   ./necromancer.sh --prep-only     # do everything EXCEPT launching Claude Code
#   ./necromancer.sh --rebuild       # force a full re-clone / re-build / re-pull
#   ./necromancer.sh --no-model      # skip the (large) model download this run
#   ./necromancer.sh --status        # show service health and exit
#   ./necromancer.sh --stop          # stop lemonade + proxy + postgres and exit
#   ./necromancer.sh -- <claude args># forward everything after -- to claude
#   ./necromancer.sh --help
#
# Config: config/necromancer.yaml (flat "key: value"). Any key may be overridden
# by an env var NECRO_<KEY>, e.g.  NECRO_MODEL=Qwen3-30B-A3B-GGUF ./necromancer.sh
#
# NOTE: intentionally NOT `set -e`. Heavy external steps (clone/pip/pull) are
# guarded per-stage so a single optional failure can't abort the whole bring-up.
set -uo pipefail

# ── Locate root (this script's dir, symlink-resolved) ───────────────────────
SELF="$(readlink -f "${BASH_SOURCE[0]}" 2>/dev/null || echo "${BASH_SOURCE[0]}")"
ROOT="$(cd "$(dirname "$SELF")" && pwd)"
CONFIG_FILE="$ROOT/config/necromancer.yaml"

# ── Pretty logging ──────────────────────────────────────────────────────────
if [ -t 1 ]; then C0=$'\033[0m'; C1=$'\033[36m'; C2=$'\033[32m'; C3=$'\033[33m'; C4=$'\033[31m'; CB=$'\033[1m'
else C0=""; C1=""; C2=""; C3=""; C4=""; CB=""; fi
stage(){ printf '\n%s━━ %s %s\n' "$CB$C1" "$*" "$C0"; }
log()  { printf '%s[necro]%s %s\n' "$C1" "$C0" "$*"; }
ok()   { printf '%s  ✓%s %s\n'    "$C2" "$C0" "$*"; }
warn() { printf '%s  ! %s%s\n'    "$C3" "$*" "$C0" >&2; }
err()  { printf '%s  ✗ %s%s\n'    "$C4" "$*" "$C0" >&2; }
die()  { err "$*"; exit 1; }

have(){ command -v "$1" >/dev/null 2>&1; }

# ── Flat-YAML config reader (env NECRO_<KEY> wins, then file, then default) ──
cfg(){ # cfg key default
  local key="$1" def="${2:-}" envname val
  envname="NECRO_$(printf '%s' "$key" | tr '[:lower:]-' '[:upper:]_')"
  if [ -n "${!envname:-}" ]; then printf '%s' "${!envname}"; return; fi
  if [ -f "$CONFIG_FILE" ]; then
    val="$(sed -nE "s/^[[:space:]]*${key}[[:space:]]*:[[:space:]]*(.*)$/\1/p" "$CONFIG_FILE" 2>/dev/null | head -1)"
    val="${val%%#*}"
    val="$(printf '%s' "$val" | sed -E 's/[[:space:]]+$//')"
    case "$val" in '"'*'"') val="${val#\"}"; val="${val%\"}";; "'"*"'") val="${val#\'}"; val="${val%\'}";; esac
    [ -n "$val" ] && { printf '%s' "$val"; return; }
  fi
  printf '%s' "$def"
}

# ── Net helpers ─────────────────────────────────────────────────────────────
port_open(){ (exec 3<>"/dev/tcp/${1:-127.0.0.1}/$2") 2>/dev/null && { exec 3>&- 3<&-; return 0; }; return 1; }
http_ok(){ curl -fsS --max-time "${2:-3}" -o /dev/null "$1" 2>/dev/null; }
wait_http(){ # wait_http url tries sleep
  local url="$1" tries="${2:-30}" slp="${3:-1}" i
  for ((i=0;i<tries;i++)); do http_ok "$url" 1 && return 0; sleep "$slp"; done; return 1; }

# ── Args ────────────────────────────────────────────────────────────────────
PREP_ONLY=0; REBUILD=0; NO_MODEL=0; DO_STATUS=0; DO_STOP=0; BACKEND=""; CLAUDE_FWD=()
while [ $# -gt 0 ]; do
  case "$1" in
    --prep-only) PREP_ONLY=1;;
    --rebuild)   REBUILD=1;;
    --no-model)  NO_MODEL=1;;
    --status)    DO_STATUS=1;;
    --stop)      DO_STOP=1;;
    --vulkan)    BACKEND=vulkan;;
    --rocm)      BACKEND=rocm;;
    --help|-h)   sed -n '1,45p' "$SELF"; exit 0;;
    --) shift; CLAUDE_FWD=("$@"); break;;
    *) CLAUDE_FWD+=("$1");;
  esac; shift
done

# ── Resolve config (defaults chosen for AMD Strix Halo / Ryzen AI MAX+) ──────
MODEL="$(cfg model               "Qwen3-Coder-30B-A3B-Instruct-GGUF")"
EMBED_MODEL="$(cfg embed_model    "Qwen3-Embedding-0.6B-GGUF")"
EMBED_DIM="$(cfg embed_dim        "1024")"
# Backend choice: --rocm (AMD ROCm/HIP GPU) or --vulkan (default). The flag
# sets LLAMACPP_BACKEND and triggers `lemonade backends install` for the
# chosen compute stack.  On the first run (or --rebuild) the flag is required;
# on subsequent runs the last choice is persisted in the config.
BACKEND="${BACKEND:-$(cfg backend "vulkan")}"      # vulkan | rocm | cpu
LLAMACPP_BACKEND="$(cfg llamacpp_backend "$BACKEND")"   # rocm | vulkan | cpu  (vulkan = reliable gfx1151 fallback)
NPU_MODEL="$(cfg npu_model     "qwen3:8b")"           # NPU coding model (FastFlowLM)
FLM_PORT="$(cfg flm_port       "52625")"              # NPU model server port
LEMONADE_REPO="$(cfg lemonade_repo "https://github.com/lemonade-sdk/lemonade")"
CLAUDE_REPO="$(cfg claude_code_repo "https://github.com/anthropics/claude-code")"
LEMONADE_PORT="$(cfg lemonade_port "8000")"
PROXY_PORT="$(cfg proxy_port      "11435")"
PG_PORT="$(cfg pg_port            "5544")"
PG_USER="$(cfg pg_user            "necromancer")"
PG_PASS="$(cfg pg_pass            "necromancer")"
PG_DB="$(cfg pg_db                "necro_rag")"
PG_CONTAINER="$(cfg pg_container  "necromancer-pg")"
PG_IMAGE="$(cfg pg_image          "docker.io/pgvector/pgvector:pg16")"
BRAVE_API_KEY="$(cfg brave_api_key "")"
WORKDIR_NAME="$(cfg workspace_dir "workspace")"
BEHOLDER_SRC="$(cfg beholder_src  "")"
BUILD_DESKTOP="$(cfg build_desktop "1")"       # 1 = build Tauri desktop app (needs rust + webkit2gtk)
BUILD_WEB_APP="$(cfg build_web_app "0")"       # 1 = build web-app served at /app
CTX_SIZE="$(cfg ctx_size "65536")"            # llama.cpp context window (tokens)
# Persist the backend choice so it survives re-runs without the flag.
if [ -f "$CONFIG_FILE" ]; then
  sed -i "/^backend:/d" "$CONFIG_FILE" 2>/dev/null || true
  printf 'backend: %s\n' "$BACKEND" >> "$CONFIG_FILE"
fi

# ── Workspace layout ────────────────────────────────────────────────────────
MINIONS="$ROOT/minions"        # cloned upstreams (lemonade, claude-code)   [gitignored]
GRIMOIRE="$ROOT/grimoire"      # shipped seed: MCP sources + proxy          [committed]
RUNTIME="$ROOT/runtime"        # built/working copies + generated config    [gitignored]
IMAGE="$ROOT/image"            # database storage (NOT the main beholder DB)[gitignored]
MODELS="$ROOT/models"          # model + lemonade cache                     [gitignored]
LOGS="$ROOT/logs"              # service logs                               [gitignored]
WORKSPACE="${NECRO_WORKSPACE:-$ROOT/$WORKDIR_NAME}"   # NECRO_WORKSPACE=/abs/path → drive a real repo (workbench delegation)
NOTEBOOK="$ROOT/notebook"; MEMORY="$ROOT/memory"; AUDIO="$ROOT/audio"; IMAGES="$ROOT/images"
SENTINEL="$RUNTIME/.initialized"
LEM_VENV="$RUNTIME/lemonade-venv"
MCP_CONFIG="$RUNTIME/mcp.json"
NECRO_MD="$ROOT/necromancer.md"
LEM_BASE="http://127.0.0.1:${LEMONADE_PORT}/api/v1"
PG_URL="postgresql://${PG_USER}:${PG_PASS}@127.0.0.1:${PG_PORT}/${PG_DB}"
# Container engine
OCI=""; have podman && OCI=podman || { have docker && OCI=docker; }

# The 10 Beholder MCP modules we wire into the recovery env.
MCP_MODULES=(notebook coding memory web recon security rag discord image audio)

# ════════════════════════════════════════════════════════════════════════════
#  Service control (used by --status / --stop and the launcher fast-path)
# ════════════════════════════════════════════════════════════════════════════
svc_pidfile(){ echo "$RUNTIME/$1.pid"; }
svc_running(){ local p; p="$(cat "$(svc_pidfile "$1")" 2>/dev/null||true)"; [ -n "$p" ] && kill -0 "$p" 2>/dev/null; }
svc_stop(){ local p; p="$(cat "$(svc_pidfile "$1")" 2>/dev/null||true)"; [ -n "$p" ] && kill "$p" 2>/dev/null && ok "stopped $1 (pid $p)"; rm -f "$(svc_pidfile "$1")"; }

cmd_status(){
  stage "status"
  if port_open 127.0.0.1 "$LEMONADE_PORT" && http_ok "$LEM_BASE/models" 3; then ok "lemonade  : up   ($LEM_BASE)"; else warn "lemonade  : down ($LEM_BASE)"; fi
  if port_open 127.0.0.1 "$FLM_PORT"; then ok "flm       : up   (http://127.0.0.1:$FLM_PORT, $NPU_MODEL on NPU)"; else warn "flm       : down (http://127.0.0.1:$FLM_PORT)"; fi
  if http_ok "http://127.0.0.1:${PROXY_PORT}/healthz" 3; then ok "proxy     : up   (http://127.0.0.1:$PROXY_PORT)"; else warn "proxy     : down (http://127.0.0.1:$PROXY_PORT)"; fi
  if port_open 127.0.0.1 "$PG_PORT"; then ok "postgres  : up   (127.0.0.1:$PG_PORT/$PG_DB)"; else warn "postgres  : down (127.0.0.1:$PG_PORT)"; fi
  if svc_running tray; then ok "tray      : up   (PID $(cat "$(svc_pidfile tray)"))"; else warn "tray      : down"; fi
  if svc_running desktop; then ok "desktop   : up   (PID $(cat "$(svc_pidfile desktop)"))"; else warn "desktop   : down"; fi
  [ -f "$NECRO_MD" ] && log "details   : $NECRO_MD"
}
cmd_stop(){
  stage "stop"
  svc_stop flm; svc_stop tray; svc_stop desktop; svc_stop proxy; svc_stop lemonade
  if [ -n "$OCI" ] && $OCI container exists "$PG_CONTAINER" 2>/dev/null; then $OCI stop "$PG_CONTAINER" >/dev/null 2>&1 && ok "stopped $PG_CONTAINER"; fi
  ok "services stopped (workspace + model preserved)"
}
[ "$DO_STATUS" = 1 ] && { cmd_status; exit 0; }
[ "$DO_STOP"   = 1 ] && { cmd_stop;   exit 0; }

# ════════════════════════════════════════════════════════════════════════════
#  Backend installation (ROCm or Vulkan GPU compute stack)
# ════════════════════════════════════════════════════════════════════════════
install_backend(){
  local label="$1"  # "rocm" or "vulkan"
  local spec; spec="llamacpp:${label}"
  log "ensuring $label backend (lemonade backends install $spec)"
  if ! lem_cli_bin >/dev/null 2>&1; then
    warn "lemonade CLI not available — skipping backend install (will use system libraries)"
    return 0
  fi
  # Check whether it's already installed by asking the server.
  local installed; installed=0
  if http_ok "http://127.0.0.1:${LEMONADE_PORT}/api/v1/health" 3; then
    LEMONADE_PORT="$LEMONADE_PORT" lem backends 2>/dev/null \
      | grep -q "llamacpp:${label}.*installable" && installed=0 || installed=1
  fi
  [ "$installed" = 1 ] && { ok "$label backend already installed"; return 0; }
  log "installing $label backend (downloads ~3.4 GB for ROCm, ~200 MB for Vulkan) ..."
  LEMONADE_PORT="$LEMONADE_PORT" lem backends install "$spec" >>"$LOGS/backend-install.log" 2>&1 \
    && ok "$label backend installed" \
    || warn "$label backend install had issues — see logs/backend-install.log (may need sudo for ROCm kernel modules)"
}

install_vulkan(){
  stage "backend: vulkan"
  if have vulkaninfo; then ok "vulkaninfo available"
  elif [ "$(id -u)" = 0 ]; then
    log "installing vulkan-tools ..."
    apt-get install -y -qq vulkan-tools 2>&1 | tail -1 \
      && ok "vulkan-tools installed" || warn "could not install vulkan-tools"
  else
    warn "vulkaninfo not found — install manually: sudo apt install vulkan-tools"
  fi
  install_backend vulkan
}

install_rocm(){
  stage "backend: rocm"
  if ! have rocminfo; then
    if [ "$(id -u)" = 0 ]; then
      log "installing rocminfo ..."
      apt-get install -y -qq rocminfo 2>&1 | tail -1 \
        && ok "rocminfo installed" || warn "rocminfo install failed"
    else
      warn "rocminfo not found — install: sudo apt install rocminfo (non-critical)"
    fi
  fi
  # The Lemonade `lemonade backends install llamacpp:rocm` command
  # auto-detects the GPU (gfx1151 on Strix Halo) and downloads the
  # matching ROCm stack + llama.cpp ROCm binary (~3.4 GB total).
  install_backend rocm
  # NPU backend via FastFlowLM — separate from the GPU path.
  # `flm` is installed via the flm deb package and serves models
  # directly on the AMD XDNA 2 NPU.
  if have flm; then
    if ! flm list --json 2>/dev/null | python3 -c "import sys,json; d=json.load(sys.stdin); exit(0 if any(m['model']=='$NPU_MODEL' for m in d['models']) else 1)" 2>/dev/null; then
      log "pulling NPU model: $NPU_MODEL"
      flm pull "$NPU_MODEL" >>"$LOGS/flm-pull.log" 2>&1 \
        && ok "NPU model $NPU_MODEL pulled" \
        || warn "could not pull NPU model $NPU_MODEL (check logs/flm-pull.log)"
    else
      ok "NPU model $NPU_MODEL already pulled"
    fi
  else
    log "flm binary not found — NPU unavailable (install FastFlowLM .deb)"
  fi
}

# ════════════════════════════════════════════════════════════════════════════
#  STAGE 1 — preflight
# ════════════════════════════════════════════════════════════════════════════
stage_preflight(){
  stage "1/12 preflight"
  local missing=0
  for t in git node npm python3 curl; do
    if have "$t"; then ok "found $t ($("$t" --version 2>/dev/null | head -1))"; else err "missing required tool: $t"; missing=1; fi
  done
  if [ -n "$OCI" ]; then ok "container engine: $OCI"; else warn "no podman/docker — the private Postgres (RAG/security vector store) will be skipped"; fi
  if   have rocminfo  && rocminfo  >/dev/null 2>&1; then ok "ROCm detected (AMD GPU compute available)"
  elif have vulkaninfo && vulkaninfo >/dev/null 2>&1; then warn "no ROCm, but Vulkan present — set llamacpp_backend: vulkan in config (reliable on gfx1151)"
  else warn "neither ROCm nor Vulkan detected — Lemonade will fall back to CPU (slow)"; fi
  [ "$missing" = 0 ] || die "install the missing tools above and re-run (Debian/Ubuntu: sudo apt install git nodejs npm python3 python3-venv curl podman)"
}

# ════════════════════════════════════════════════════════════════════════════
#  STAGE 2 — dirs
# ════════════════════════════════════════════════════════════════════════════
stage_dirs(){
  stage "2/12 workspace layout"
  mkdir -p "$MINIONS" "$GRIMOIRE/mcp" "$GRIMOIRE/proxy" "$RUNTIME/mcp" "$IMAGE/pg" \
           "$MODELS" "$LOGS" "$WORKSPACE" "$NOTEBOOK" "$MEMORY" "$AUDIO" "$IMAGES" "$ROOT/config"
  ok "tree ready under $ROOT"
}

# ════════════════════════════════════════════════════════════════════════════
#  STAGE 3 — grimoire (seed shipped MCP sources + proxy from .beholder/)
#  Skipped on a recovery clone, where grimoire/ already ships in git.
# ════════════════════════════════════════════════════════════════════════════
detect_beholder(){
  local c
  for c in "$BEHOLDER_SRC" "$HOME/.beholder" "/home/execute/.beholder" "$ROOT/../.beholder"; do
    [ -n "$c" ] && [ -d "$c/mcp" ] && { (cd "$c" && pwd); return 0; }
  done; return 1
}
stage_grimoire(){
  stage "3/12 grimoire (shipped MCP sources)"
  if [ -n "$(ls -A "$GRIMOIRE/mcp" 2>/dev/null)" ] && [ "$REBUILD" != 1 ]; then
    ok "grimoire already seeded ($(ls "$GRIMOIRE/mcp" | wc -l) modules) — using shipped sources"; return 0
  fi
  local src; if ! src="$(detect_beholder)"; then
    if [ -n "$(ls -A "$GRIMOIRE/mcp" 2>/dev/null)" ]; then ok "no .beholder source, but grimoire is populated — continuing"; return 0; fi
    die "first-run seeding needs the Beholder MCP sources. Set 'beholder_src:' in config, or pre-populate $GRIMOIRE/mcp/."
  fi
  log "seeding from $src (sources only — node_modules/dist are rebuilt later)"
  local m d
  for m in "${MCP_MODULES[@]}"; do
    d="$src/mcp/beholder.$m"
    [ -d "$d" ] || { warn "module beholder.$m not found in source — skipping"; continue; }
    mkdir -p "$GRIMOIRE/mcp/$m"
    cp -r "$d/src" "$GRIMOIRE/mcp/$m/" 2>/dev/null || true
    for f in package.json package-lock.json tsconfig.json; do cp "$d/$f" "$GRIMOIRE/mcp/$m/" 2>/dev/null || true; done
    ok "seeded $m"
  done
  # The Anthropic <-> OpenAI bridge (so Claude Code can talk to Lemonade).
  if [ -f "$src/claude-lms/proxy.mjs" ]; then
    cp "$src/claude-lms/proxy.mjs" "$GRIMOIRE/proxy/proxy.mjs"
    printf '{\n  "name": "necromancer-proxy",\n  "type": "module",\n  "private": true\n}\n' > "$GRIMOIRE/proxy/package.json"
    ok "seeded Anthropic↔OpenAI proxy"
  else
    warn "proxy.mjs not found at $src/claude-lms/ — Claude Code↔Lemonade bridge must be supplied manually"
  fi
}

# ════════════════════════════════════════════════════════════════════════════
#  STAGE 4 — minions (clone Lemonade + Claude Code)
# ════════════════════════════════════════════════════════════════════════════
clone_or_update(){ # clone_or_update url dest
  local url="$1" dest="$2"
  if [ -d "$dest/.git" ]; then
    if [ "$REBUILD" = 1 ]; then ( cd "$dest" && git pull --ff-only -q ) 2>/dev/null && ok "updated $(basename "$dest")" || warn "could not fast-forward $(basename "$dest")"
    else ok "$(basename "$dest") already cloned"; fi
  else
    log "cloning $url"
    git clone --depth 1 "$url" "$dest" 2>&1 | sed 's/^/    /' && ok "cloned $(basename "$dest")" || warn "clone failed: $url"
  fi
}
stage_minions(){
  stage "4/12 minions (clone upstreams)"
  clone_or_update "$LEMONADE_REPO" "$MINIONS/lemonade"
  clone_or_update "$CLAUDE_REPO"   "$MINIONS/claude-code"
  # Ensure a runnable `claude` binary. Prefer one already on PATH; else install
  # the published CLI into a self-contained local prefix under minions/.
  if have claude; then ok "claude CLI on PATH: $(command -v claude)"
  elif [ -x "$MINIONS/claude-cli/node_modules/.bin/claude" ]; then ok "claude CLI present (local prefix)"
  else
    log "installing @anthropic-ai/claude-code into $MINIONS/claude-cli"
    mkdir -p "$MINIONS/claude-cli"
    ( cd "$MINIONS/claude-cli" && npm install --no-fund --no-audit @anthropic-ai/claude-code ) 2>&1 | sed 's/^/    /' \
      && ok "claude CLI installed" || warn "claude CLI install failed — set CLAUDE_BIN or install Claude Code manually"
  fi
}

# ════════════════════════════════════════════════════════════════════════════
#  STAGE 5 — build every MCP module (npm ci + tsc)
# ════════════════════════════════════════════════════════════════════════════
stage_mcp_build(){
  stage "5/12 build MCP modules"
  local m s d
  for m in "${MCP_MODULES[@]}"; do
    s="$GRIMOIRE/mcp/$m"; d="$RUNTIME/mcp/$m"
    [ -d "$s" ] || { warn "no source for $m — skipping"; continue; }
    if [ -f "$d/dist/index.js" ] && [ "$REBUILD" != 1 ]; then ok "$m already built"; continue; fi
    mkdir -p "$d"
    cp -r "$s/." "$d/"
    log "building $m …"
    ( cd "$d" \
        && { [ -f package-lock.json ] && npm ci --no-fund --no-audit || npm install --no-fund --no-audit; } \
        && npm run build ) >"$LOGS/build-$m.log" 2>&1 \
      && { [ -f "$d/dist/index.js" ] && ok "built $m" || warn "$m: build ran but dist/index.js missing (see logs/build-$m.log)"; } \
      || warn "$m: build failed (see $LOGS/build-$m.log)"
  done
}

# ════════════════════════════════════════════════════════════════════════════
#  STAGE 6 — Lemonade install + model pull
# ════════════════════════════════════════════════════════════════════════════
# Upstream lemonade-sdk/lemonade is a CMake/C++ project, NOT pip-installable:
#   server binary = `lemond` (HTTP API, takes --port);  client = `lemonade` (pull/list).
# Resolve whichever exists: a from-source build in the clone (build/lemond,
# build/lemonade), or a release install on PATH (.deb / .rpm / PPA / snap).
LEM_BUILD="$MINIONS/lemonade/build"
lem_server_bin(){   # the `lemond` HTTP server (do NOT use `lemonade-server` here — that is the client)
  if   [ -x "$LEM_BUILD/lemond" ]; then echo "$LEM_BUILD/lemond"
  elif command -v lemond >/dev/null 2>&1; then command -v lemond
  else return 1; fi
}
lem_cli_bin(){      # the `lemonade` client (model pull/list/…)
  if   [ -x "$LEM_BUILD/lemonade" ]; then echo "$LEM_BUILD/lemonade"
  elif command -v lemonade        >/dev/null 2>&1; then command -v lemonade
  elif command -v lemonade-server >/dev/null 2>&1; then command -v lemonade-server
  else return 1; fi
}
lem(){ local b; b="$(lem_cli_bin)" || { warn "lemonade client not found"; return 1; }; "$b" "$@" 2>>"$LOGS/lemonade-cli.log"; }
stage_lemonade(){
  stage "6/12 Lemonade (local C++ model server)"
  # Build the C++ server from the clone (server=`lemond`, client=`lemonade`).
  # First configure+build is slow and fetches deps; a release install already on
  # PATH (lemond) is reused as-is. setup.sh (system build deps, may sudo) is left
  # to the user — necromancer only runs the unprivileged cmake build.
  local srv; srv="$(lem_server_bin)" || srv=""
  if [ -z "$srv" ] || [ "$REBUILD" = 1 ]; then
    if [ ! -d "$MINIONS/lemonade" ]; then
      warn "no lemonade clone at $MINIONS/lemonade — clone it then re-run with --rebuild; skipping model server"; return 0
    fi
    if ! have cmake; then
      warn "cmake/ninja/compiler missing — install build deps once:  ( cd $MINIONS/lemonade && ./setup.sh )"
      warn "then re-run necromancer.  Skipping model server this run."; return 0
    fi
    log "building C++ lemonade from source (first time is slow — fetches deps) → logs/lemonade-build.log"
    ( cd "$MINIONS/lemonade" \
        && { [ -f build/CMakeCache.txt ] || cmake --preset default; } \
        && cmake --build --preset default ) >"$LOGS/lemonade-build.log" 2>&1 \
      && ok "lemonade built" \
      || { warn "lemonade build failed — likely missing C++ build deps."
           warn "Run once (installs deps, may prompt for sudo):  ( cd $MINIONS/lemonade && ./setup.sh )"
           warn "then re-run necromancer.  See logs/lemonade-build.log.  Skipping model server."; return 0; }
    srv="$(lem_server_bin)" || srv=""
  else ok "lemonade already built ($srv)"; fi
  [ -n "$srv" ] && [ -x "$srv" ] || { warn "lemond server binary not found after build (see logs/lemonade-build.log) — skipping model server"; return 0; }

  if [ "$NO_MODEL" = 1 ]; then warn "--no-model: skipping model download"; return 0; fi
  # Models land under MODELS/ (keep them inside the workspace, not in ~/.cache).
  # lemond/lemonade honor LEMONADE_CACHE_DIR + HF_HOME (docs: custom-models.md).
  export LEMONADE_CACHE_DIR="$MODELS" HF_HOME="$MODELS/hf"
  log "pulling coding model: $MODEL  (large — first time only)"
  lem pull "$MODEL"       && ok "model ready: $MODEL"       || warn "could not pull $MODEL — pull it manually later: lemonade pull $MODEL"
  log "pulling embedding model: $EMBED_MODEL"
  lem pull "$EMBED_MODEL" && ok "embeddings ready: $EMBED_MODEL" || warn "could not pull $EMBED_MODEL (RAG vector search will be limited)"
}

# ════════════════════════════════════════════════════════════════════════════
#  STAGE 7 — private Postgres (pgvector) in image/  — NOT the main beholder DBs
# ════════════════════════════════════════════════════════════════════════════
pg_exec(){ $OCI exec -i "$PG_CONTAINER" psql -v ON_ERROR_STOP=1 -U "$PG_USER" "$@"; }
stage_database(){
  stage "7/12 private database (image/)"
  [ -n "$OCI" ] || { warn "no container engine — skipping DB (rag/security vector store unavailable)"; return 0; }
  if $OCI container exists "$PG_CONTAINER" 2>/dev/null; then
    $OCI start "$PG_CONTAINER" >/dev/null 2>&1 && ok "started $PG_CONTAINER"
  else
    log "pulling $PG_IMAGE …"; $OCI pull "$PG_IMAGE" >/dev/null 2>&1 || warn "image pull failed (offline?)"
    log "launching $PG_CONTAINER on 127.0.0.1:$PG_PORT (data → image/pg)"
    $OCI run -d --name "$PG_CONTAINER" \
      -e POSTGRES_USER="$PG_USER" -e POSTGRES_PASSWORD="$PG_PASS" -e POSTGRES_DB=postgres \
      -p "127.0.0.1:${PG_PORT}:5432" \
      -v "$IMAGE/pg:/var/lib/postgresql/data" \
      --restart unless-stopped "$PG_IMAGE" >/dev/null 2>&1 \
      && ok "container up" || { warn "could not start Postgres — skipping DB"; return 0; }
  fi
  log "waiting for Postgres…"
  local i; for ((i=0;i<30;i++)); do $OCI exec "$PG_CONTAINER" pg_isready -U "$PG_USER" >/dev/null 2>&1 && break; sleep 1; done
  # Create the RAG DB + schema (embedding dim templated to the chosen model).
  pg_exec -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='$PG_DB'" 2>/dev/null | grep -q 1 \
    || pg_exec -d postgres -c "CREATE DATABASE \"$PG_DB\" OWNER \"$PG_USER\";" >/dev/null 2>&1 && ok "database $PG_DB ready"
  pg_exec -d "$PG_DB" >/dev/null 2>&1 <<SQL && ok "schema applied (vector dim = $EMBED_DIM)" || warn "schema apply had issues"
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE TABLE IF NOT EXISTS documents (
  id BIGSERIAL PRIMARY KEY, namespace TEXT NOT NULL DEFAULT 'default',
  source TEXT NOT NULL, source_kind TEXT NOT NULL DEFAULT 'file', title TEXT,
  sha256 TEXT, bytes BIGINT, indexed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  UNIQUE (namespace, source));
CREATE INDEX IF NOT EXISTS idx_documents_namespace ON documents (namespace);
CREATE INDEX IF NOT EXISTS idx_documents_source_trgm ON documents USING gin (source gin_trgm_ops);
CREATE TABLE IF NOT EXISTS chunks (
  id BIGSERIAL PRIMARY KEY, document_id BIGINT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  chunk_index INT NOT NULL, content TEXT NOT NULL, token_count INT,
  embedding vector($EMBED_DIM),
  tsv tsvector GENERATED ALWAYS AS (to_tsvector('english', content)) STORED,
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb, UNIQUE (document_id, chunk_index));
CREATE INDEX IF NOT EXISTS idx_chunks_document ON chunks (document_id);
CREATE INDEX IF NOT EXISTS idx_chunks_tsv ON chunks USING gin (tsv);
CREATE INDEX IF NOT EXISTS idx_chunks_embedding_hnsw ON chunks USING hnsw (embedding vector_cosine_ops) WITH (m=16, ef_construction=64);
SQL
}

# ════════════════════════════════════════════════════════════════════════════
#  STAGE 8 — generate the MCP config wired to the recovery services
# ════════════════════════════════════════════════════════════════════════════
mcp_entry(){ # mcp_entry name "ENV_JSON"
  printf '    "beholder.%s": { "command": "node", "args": ["%s/mcp/%s/dist/index.js"]%s }' \
    "$1" "$RUNTIME" "$1" "$2"
}
stage_mcp_config(){
  stage "8/12 MCP config"
  local nl=$',\n'
  {
    echo '{'
    echo '  "mcpServers": {'
    {
      mcp_entry notebook ", \"env\": { \"NOTEBOOK_PATH\": \"$NOTEBOOK\" }"
      printf '%s' "$nl"; mcp_entry coding ", \"env\": { \"CODING_WORKSPACE_PATH\": \"$WORKSPACE\" }"
      printf '%s' "$nl"; mcp_entry memory ", \"env\": { \"MEMORY_PATH\": \"$MEMORY/memory\", \"CODING_WORKSPACE_PATH\": \"$WORKSPACE\" }"
      printf '%s' "$nl"; mcp_entry web ", \"env\": { \"BRAVE_API_KEY\": \"$BRAVE_API_KEY\" }"
      printf '%s' "$nl"; mcp_entry recon ""
      printf '%s' "$nl"; mcp_entry security ", \"env\": { \"AUDITOR_URL\": \"\" }"
      printf '%s' "$nl"; mcp_entry rag ", \"env\": { \"BEHOLDER_PG_URL\": \"$PG_URL\", \"BEHOLDER_PG_CONTAINER\": \"$PG_CONTAINER\", \"BEHOLDER_URL\": \"$LEM_BASE\", \"BEHOLDER_EMBED_MODEL\": \"$EMBED_MODEL\", \"BEHOLDER_EMBED_DIM\": \"$EMBED_DIM\" }"
      printf '%s' "$nl"; mcp_entry discord ", \"env\": { \"BEHOLDER_DISCORD_CONFIG\": \"$ROOT/config/discord.yaml\" }"
      printf '%s' "$nl"; mcp_entry image ", \"env\": { \"BEHOLDER_URL\": \"$LEM_BASE\", \"BEHOLDER_IMAGE_OUTPUT_PATH\": \"$IMAGES\", \"CODING_WORKSPACE_PATH\": \"$WORKSPACE\" }"
      printf '%s' "$nl"; mcp_entry audio ", \"env\": { \"BEHOLDER_URL\": \"$LEM_BASE\", \"BEHOLDER_AUDIO_OUTPUT_PATH\": \"$AUDIO\", \"CODING_WORKSPACE_PATH\": \"$WORKSPACE\" }"
      printf '\n'
    }
    echo '  }'
    echo '}'
  } > "$MCP_CONFIG"
  # Validate; only modules that actually built will work, but the JSON must parse.
  if python3 -c "import json,sys; json.load(open('$MCP_CONFIG'))" 2>/dev/null; then
    ok "wrote $MCP_CONFIG ($(python3 -c "import json;print(len(json.load(open('$MCP_CONFIG'))['mcpServers']))") servers)"
  else err "generated mcp.json is invalid JSON — inspect $MCP_CONFIG"; fi
}

# ════════════════════════════════════════════════════════════════════════════
#  STAGE 9 — bring up services (lemonade + proxy + tray)
# ════════════════════════════════════════════════════════════════════════════
start_lemonade(){
  if port_open 127.0.0.1 "$LEMONADE_PORT" && http_ok "$LEM_BASE/models" 3; then ok "lemonade already serving on :$LEMONADE_PORT"; return 0; fi
  local srv; srv="$(lem_server_bin)" || srv=""
  if [ -z "$srv" ] || [ ! -x "$srv" ]; then
    warn "lemond not found — attempting to build from source"
    if [ -d "$MINIONS/lemonade" ] && have cmake; then
      log "building lemonade C++ server → logs/lemonade-build.log"
      ( cd "$MINIONS/lemonade" \
          && { [ -f build/CMakeCache.txt ] || cmake --preset default; } \
          && cmake --build --preset default ) >"$LOGS/lemonade-build.log" 2>&1 \
        && ok "lemonade built" \
        || { warn "lemonade build failed — see logs/lemonade-build.log"; return 0; }
      srv="$(lem_server_bin)" || srv=""
    else
      warn "no lemonade source or cmake — model unavailable (run stage 6 / setup.sh)"; return 0
    fi
  fi
  [ -n "$srv" ] && [ -x "$srv" ] || { warn "lemond still not found after build attempt — giving up"; return 0; }
  export LEMONADE_CACHE_DIR="$MODELS" HF_HOME="$MODELS/hf"
  # Default context size: 64K (up from 4096). Bumped because Claude Code routinely
  # exceeds the tiny default on long agentic chains. Set env LEMONADE_CTX_SIZE or
  # configure via the load API to override.
  export LEMONADE_CTX_SIZE="${LEMONADE_CTX_SIZE:-$CTX_SIZE}"
  log "starting lemond (backend=$LLAMACPP_BACKEND, ctx=${LEMONADE_CTX_SIZE}) → logs/lemonade.log"
  nohup "$srv" --port "$LEMONADE_PORT" >"$LOGS/lemonade.log" 2>&1 &
  echo $! > "$(svc_pidfile lemonade)"
  wait_http "$LEM_BASE/models" 60 1 && ok "lemonade up on :$LEMONADE_PORT" || warn "lemonade didn't answer in 60s — check logs/lemonade.log"
}
start_proxy(){
  local npu_upstream="${1:-}" npu_model="${2:-}"
  local model_opus="${3:-$MODEL}" model_sonnet="${4:-$MODEL}" model_haiku="${5:-$MODEL}" default_model="${6:-$MODEL}"
  if http_ok "http://127.0.0.1:${PROXY_PORT}/healthz" 2; then ok "proxy already up on :$PROXY_PORT"; return 0; fi
  [ -f "$GRIMOIRE/proxy/proxy.mjs" ] || { warn "no proxy.mjs — Claude Code can't reach the local model"; return 0; }
  log "starting Anthropic↔OpenAI proxy → logs/proxy.log"
  ( cd "$GRIMOIRE/proxy" \
    && PORT="$PROXY_PORT" UPSTREAM_URL="$LEM_BASE" UPSTREAM_KEY="lemonade" \
       NPU_UPSTREAM_URL="${npu_upstream}" NPU_MODEL="${npu_model}" \
       MODEL_OPUS="${model_opus}" MODEL_SONNET="${model_sonnet}" \
       MODEL_HAIKU="${model_haiku}" DEFAULT_MODEL="${default_model}" \
       nohup node "$GRIMOIRE/proxy/proxy.mjs" >"$LOGS/proxy.log" 2>&1 & echo $! > "$(svc_pidfile proxy)" )
  wait_http "http://127.0.0.1:${PROXY_PORT}/healthz" 20 1 && ok "proxy up on :$PROXY_PORT" || warn "proxy didn't answer — check logs/proxy.log"
}
# ── NPU model server (FastFlowLM) — runs alongside lemond for --rocm ──────
start_flm(){
  if have flm; then
    if port_open 127.0.0.1 "$FLM_PORT"; then ok "FLM already serving on :$FLM_PORT"; return 0; fi
    # Verify the NPU model exists before starting.
    if ! flm list --json 2>/dev/null | python3 -c "import sys,json; d=json.load(sys.stdin); exit(0 if any(m['model']=='$NPU_MODEL' and m['installed'] for m in d['models']) else 1)" 2>/dev/null; then
      log "NPU model $NPU_MODEL not pulled yet — attempting pull"
      flm pull "$NPU_MODEL" >>"$LOGS/flm-pull.log" 2>&1 \
        && ok "pulled $NPU_MODEL" || { warn "cannot serve NPU model — skipping FLM"; return 0; }
    fi
    log "starting FLM serve ($NPU_MODEL) → logs/flm.log"
    nohup flm serve "$NPU_MODEL" --port "$FLM_PORT" >"$LOGS/flm.log" 2>&1 &
    echo $! > "$(svc_pidfile flm)"
    # Wait for the FLM server to start (it responds at /v1/chat/completions)
    local i
    for ((i=0;i<60;i++)); do
      if curl -fsS --max-time 1 "http://127.0.0.1:${FLM_PORT}/v1/chat/completions" -d '{"model":"'$NPU_MODEL'","messages":[{"role":"user","content":"hi"}],"max_tokens":1}' -o /dev/null 2>/dev/null; then
        ok "FLM up on :$FLM_PORT ($NPU_MODEL on NPU)"
        return 0
      fi
      sleep 1
    done
    warn "FLM didn't answer in 60s — check logs/flm.log"
    svc_stop flm
  else
    log "flm not installed — NPU model server not available"
  fi
}
stop_flm(){
  svc_stop flm
}

# ── Tray app (system-tray icon, connects to a running lemond) ──────────────
start_tray(){
  if svc_running tray; then ok "lemonade-tray already running"; return 0; fi
  local tray_bin="$LEM_BUILD/lemonade-tray"
  [ -x "$tray_bin" ] || { warn "lemonade-tray not built — skip tray icon"; return 0; }
  log "starting lemonade-tray → logs/tray.log"
  nohup "$tray_bin" --port "$LEMONADE_PORT" >"$LOGS/tray.log" 2>&1 &
  echo $! > "$(svc_pidfile tray)"
  # brief wait; tray connects to lemond and blocks until exit
  sleep 1
  if svc_running tray; then ok "tray icon up (PID $(cat "$(svc_pidfile tray)"))"; else warn "tray exited — check logs/tray.log"; fi
}
stop_tray(){
  svc_stop tray
}

# ── Desktop app (Tauri GUI — optional build) ──────────────────────────────
stage_desktop(){
  stage "10/12 desktop app"
  [ "$BUILD_DESKTOP" != 1 ] && { log "BUILD_DESKTOP=0 — skipping desktop app build"; return 0; }
  have cargo && have rustc || { warn "Rust toolchain not found — skipping desktop app (install rustup)"; return 0; }
  local tauri_out="$LEM_BUILD/app/lemonade-app"
  if [ -x "$tauri_out" ] && [ "$REBUILD" != 1 ]; then ok "desktop app already built ($tauri_out)"; return 0; fi
  if [ ! -d "$MINIONS/lemonade" ]; then warn "no lemonade clone — skipping desktop app"; return 0; fi
  log "building Tauri desktop app (first build is slow — downloads Rust crates + npm deps) → logs/tauri-build.log"
  # Ensure npm deps are installed in the app directory
  ( cd "$MINIONS/lemonade/src/app" && npm install --no-fund --no-audit ) >>"$LOGS/tauri-build.log" 2>&1
  ( cd "$MINIONS/lemonade" \
      && cmake --build --preset default --target tauri-app ) >"$LOGS/tauri-build.log" 2>&1 \
    && ok "desktop app built ($tauri_out)" \
    || warn "Tauri app build failed — see logs/tauri-build.log"
}
start_desktop(){
  if svc_running desktop; then ok "desktop app already running"; return 0; fi
  local app="$LEM_BUILD/app/lemonade-app"
  [ -x "$app" ] || { warn "desktop app not built — skip"; return 0; }
  log "launching desktop app → logs/desktop.log"
  nohup "$app" >"$LOGS/desktop.log" 2>&1 &
  echo $! > "$(svc_pidfile desktop)"
  sleep 2
  if svc_running desktop; then ok "desktop app launched (PID $(cat "$(svc_pidfile desktop)"))"; else warn "desktop app exited — check logs/desktop.log"; fi
}
stop_desktop(){
  svc_stop desktop
}

stage_services(){
  stage "9/12 services up"
  start_lemonade
  # Install the GPU compute backend (ROCm or Vulkan) now that lemond is up.
  # This downloads the llama.cpp binary + AMD drivers via lemond's backend API.
  local flm_upstream="" flm_npu_model=""
  if [ "$BACKEND" = rocm ]; then
    install_rocm
    # Start the NPU model server (FastFlowLM) if available.
    start_flm
    if port_open 127.0.0.1 "$FLM_PORT"; then
      flm_upstream="http://127.0.0.1:${FLM_PORT}/v1"
      flm_npu_model="$NPU_MODEL"
      ok "FLM NPU server ready — proxy will route $NPU_MODEL to NPU"
    fi
  elif [ "$BACKEND" = vulkan ]; then
    install_vulkan
  else
    log "backend=$BACKEND — no GPU compute stack to install"
  fi
  start_proxy "$flm_upstream" "$flm_npu_model"
  start_tray
}

# ════════════════════════════════════════════════════════════════════════════
#  STAGE 10 — write necromancer.md (full environment breakdown)
# ════════════════════════════════════════════════════════════════════════════
stage_doc(){
  stage "11/12 necromancer.md"
  local built; built=0; local m
  for m in "${MCP_MODULES[@]}"; do [ -f "$RUNTIME/mcp/$m/dist/index.js" ] && built=$((built+1)); done
  cat > "$NECRO_MD" <<MD
# necromancer — recovery environment

_Generated $(date '+%Y-%m-%d %H:%M:%S') by \`necromancer.sh\`. Regenerated on every run._

This directory is a self-contained, relocatable agentic-coding fallback: a local
model (served by Lemonade), Claude Code in YOLO mode, and the Beholder MCP
toolkit pointed at a **private** database — never the main Beholder stack.

## Services & connection strings

| Service        | Endpoint                                   | Notes |
|----------------|--------------------------------------------|-------|
| Lemonade (LLM) | \`$LEM_BASE\` | OpenAI-compatible; backend \`$LLAMACPP_BACKEND\` |
| Proxy (bridge) | \`http://127.0.0.1:$PROXY_PORT\` | Anthropic ↔ OpenAI; Claude Code points here |
| Postgres       | \`$PG_URL\` | pgvector, dim $EMBED_DIM, data in \`image/pg/\` |

- **Coding model:** \`$MODEL\`
- **Embedding model:** \`$EMBED_MODEL\` (dim $EMBED_DIM)
- **Claude Code auth:** \`ANTHROPIC_BASE_URL=http://127.0.0.1:$PROXY_PORT\` (token is a local placeholder)

## MCP servers — $built/${#MCP_MODULES[@]} built

Config: \`runtime/mcp.json\`. Fully functional in this recovery context:
\`coding\`, \`notebook\`, \`memory\`, \`web\` (DuckDuckGo fallback w/o a Brave key),
\`recon\`, \`rag\` (keyword always; vector search needs the embedding endpoint),
\`security\` (heuristics; \`AUDITOR_URL\` unset). Degraded without a media backend:
\`image\`, \`audio\` (need an SD/TTS server, not Lemonade). \`discord\` needs
\`config/discord.yaml\`.

## Layout

\`\`\`
$ROOT
├── necromancer.sh        the script (committed)
├── config/               YAML config (committed)
├── grimoire/             shipped seed: MCP sources + proxy (committed)
├── minions/              cloned Lemonade + Claude Code        (gitignored)
├── runtime/              built MCPs + generated mcp.json      (gitignored)
├── image/                private Postgres data                (gitignored)
├── models/               downloaded model + cache             (gitignored)
├── workspace/            your coding workspace                (gitignored)
├── notebook/ memory/     MCP data dirs                        (gitignored)
└── logs/                 service logs                         (gitignored)
\`\`\`

## Operate

\`\`\`bash
./necromancer.sh            # build (first run) or launch (after)
./necromancer.sh --status   # service health
./necromancer.sh --stop     # stop lemonade + proxy + postgres
./necromancer.sh --rebuild  # force full rebuild
./necromancer.sh --prep-only
\`\`\`

To switch the model, edit \`config/necromancer.yaml\` (\`model:\`) and re-run.
MD
  ok "wrote $NECRO_MD"
}

# ════════════════════════════════════════════════════════════════════════════
#  STAGE 12 — launch Claude Code (YOLO), wired to the local model + MCPs
# ════════════════════════════════════════════════════════════════════════════
detect_claude(){
  [ -n "${CLAUDE_BIN:-}" ] && [ -x "$CLAUDE_BIN" ] && { printf '%s' "$CLAUDE_BIN"; return; }
  have claude && { command -v claude; return; }
  [ -x "$MINIONS/claude-cli/node_modules/.bin/claude" ] && { printf '%s' "$MINIONS/claude-cli/node_modules/.bin/claude"; return; }
  printf ''
}
stage_launch(){
  stage "12/12 launch Claude Code (YOLO)"
  local cb; cb="$(detect_claude)"
  [ -n "$cb" ] || die "no 'claude' binary found — set CLAUDE_BIN or re-run (minions stage installs it)"
  export ANTHROPIC_BASE_URL="http://127.0.0.1:${PROXY_PORT}"
  export ANTHROPIC_AUTH_TOKEN="${ANTHROPIC_AUTH_TOKEN:-necromancer-local}"
  export ANTHROPIC_API_KEY="${ANTHROPIC_API_KEY:-necromancer-local}"
  export DISABLE_TELEMETRY=1 DISABLE_AUTOUPDATER=1 DISABLE_ERROR_REPORTING=1
  http_ok "http://127.0.0.1:${PROXY_PORT}/healthz" 2 || warn "proxy not healthy — Claude may hang on first request (see logs/proxy.log)"
  log "model → $MODEL   |   MCPs → runtime/mcp.json   |   workspace → $WORKSPACE"
  log "launching: claude --dangerously-skip-permissions --mcp-config runtime/mcp.json"
  cd "$WORKSPACE"
  exec "$cb" --dangerously-skip-permissions --mcp-config "$MCP_CONFIG" "${CLAUDE_FWD[@]}"
}

# ════════════════════════════════════════════════════════════════════════════
#  Orchestration
# ════════════════════════════════════════════════════════════════════════════
main(){
  printf '%s\n' "${CB}${C1}🜏 necromancer${C0} — recovery environment @ $ROOT"
  [ -f "$CONFIG_FILE" ] || warn "no config/necromancer.yaml — using built-in defaults"

  if [ -f "$SENTINEL" ] && [ "$REBUILD" != 1 ]; then
    log "environment already built — launcher mode (use --rebuild to redo)"
    stage_database     # ensure pg is up
    stage_services     # ensure lemonade + proxy + tray are up
    stage_doc          # refresh connection info
    [ "$BUILD_DESKTOP" = 1 ] && start_desktop
  else
    stage_preflight
    stage_dirs
    stage_grimoire
    stage_minions
    stage_mcp_build
    stage_lemonade
    stage_database
    stage_mcp_config
    stage_services
    stage_desktop      # build Tauri GUI (optional)
    stage_doc
    touch "$SENTINEL"
    stage "first-run complete"
    ok "environment built. Connection details: necromancer.md"
  fi

  if [ "$PREP_ONLY" = 1 ]; then
    cmd_status
    log "--prep-only: not launching Claude Code. Run ./necromancer.sh to launch."
    exit 0
  fi
  stage_launch
}
main
