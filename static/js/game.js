let ws;
const MAX_MISTAKES = 3;

// Determine mode and persistent player ID
let mode = 'coop';
let lang = 'en';
let maxPlayers = 2;
let coopType = 'together';
let difficulty = 'medium';
let yearFrom = '';
let yearTo = '';
let genre = '';
let playerName = (typeof authUsername !== 'undefined' && authUsername) ? authUsername : (sessionStorage.getItem('cinematic_name') || '');
let pid = sessionStorage.getItem('cinematic_pid');
if (!pid) {
    pid = 'player_' + Math.random().toString(36).substr(2, 9);
    sessionStorage.setItem('cinematic_pid', pid);
}

function initGame() {
    const params = new URLSearchParams(window.location.search);
    if (params.has('mode')) mode = params.get('mode');
    if (params.has('lang')) lang = params.get('lang');
    if (params.has('max_players')) maxPlayers = params.get('max_players');
    if (params.has('coop_type')) coopType = params.get('coop_type');
    if (params.has('difficulty')) difficulty = params.get('difficulty');
    if (params.has('year_from')) yearFrom = params.get('year_from').trim();
    if (params.has('year_to')) yearTo = params.get('year_to').trim();
    if (params.has('genre')) genre = params.get('genre').trim();
    if (params.has('username')) {
        const urlUser = params.get('username').trim();
        if (urlUser) playerName = urlUser;
    }
    if (playerName) {
        sessionStorage.setItem('cinematic_name', playerName);
    }
    
    // Normalize single-year search
    if (yearFrom && !yearTo) yearTo = yearFrom;
    if (!yearFrom && yearTo) yearFrom = yearTo;

    initWebSocket();
    initKeyboard();
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initGame);
} else {
    initGame();
}

let reconnectTimer = null;
let connectionAttempts = 0;

function initWebSocket() {
    if (typeof roomCode === 'undefined' || !roomCode) {
        console.error("Room code is not defined");
        return;
    }

    if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
        return;
    }

    connectionAttempts++;
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const queryParams = {
        mode,
        pid,
        lang,
        max_players: maxPlayers,
        coop_type: coopType,
        difficulty,
        year_from: yearFrom,
        year_to: yearTo,
        genre
    };
    if (playerName) {
        queryParams.username = playerName;
    }
    const query = new URLSearchParams(queryParams).toString();
    const wsUrl = `${protocol}//${window.location.host}/ws/game/${roomCode}/?${query}`;
    
    try {
        ws = new WebSocket(wsUrl);
    } catch (e) {
        console.error("Failed to construct WebSocket:", e);
        showConnectionError();
        return;
    }

    ws.onopen = () => {
        connectionAttempts = 0;
        console.log("WebSocket connected to room", roomCode);
    };

    ws.onmessage = (e) => {
        try {
            const data = JSON.parse(e.data);
            if (data.type === 'init' || data.type === 'update') {
                if (data.html) {
                    const container = document.getElementById('game-container');
                    if (container) {
                        container.innerHTML = data.html;
                    }
                    
                    // Maintain cursor position if they are typing
                    const activeEl = document.activeElement;
                    if (activeEl && activeEl.id === 'lobby-name-input') {
                        const newEl = document.getElementById('lobby-name-input');
                        if (newEl) {
                            newEl.focus();
                            const val = newEl.value;
                            newEl.value = '';
                            newEl.value = val;
                        }
                    } else if (document.getElementById('lobby-name-input')) {
                        // Set default name if empty and not focused
                        const nameInput = document.getElementById('lobby-name-input');
                        if (!nameInput.value) {
                            const savedName = sessionStorage.getItem('cinematic_name') || `Player ${pid.substr(7,4)}`;
                            nameInput.value = savedName;
                            window.setPlayerName(savedName);
                        }
                    }
                }
            }
        } catch (err) {
            console.error("Error processing websocket message:", err);
        }
    };
    
    ws.onerror = (err) => {
        console.error("WebSocket error", err);
    };

    ws.onclose = (e) => {
        console.warn("WebSocket closed:", e);
        const container = document.getElementById('game-container');
        if (container && container.querySelector('.game-loading')) {
            showConnectionError();
            if (!reconnectTimer && connectionAttempts <= 5) {
                reconnectTimer = setTimeout(() => {
                    reconnectTimer = null;
                    initWebSocket();
                }, 2000);
            }
        }
    };

    // Failsafe timer: If still stuck on loading screen after 6 seconds, show retry UI
    setTimeout(() => {
        const container = document.getElementById('game-container');
        if (container && container.querySelector('.game-loading')) {
            showConnectionError();
        }
    }, 6000);
}

function showConnectionError() {
    const container = document.getElementById('game-container');
    if (!container) return;
    const loadingElem = container.querySelector('.game-loading');
    if (loadingElem) {
        loadingElem.innerHTML = `
            <div class="loading-indicator"></div>
            <h2 class="gradient-text">Connecting to game server...</h2>
            <p style="margin: 6px 0 16px; color: var(--muted); font-size: 14px;">Connection is taking a moment. Reconnecting automatically or click below to retry.</p>
            <button class="btn btn-primary" onclick="window.location.reload()" style="padding: 10px 24px; font-size: 14px; cursor: pointer;">Retry Now</button>
        `;
    }
}

function initKeyboard() {
    // Support physical keyboard
    document.addEventListener('keydown', (e) => {
        // Don't capture keyboard if they are typing in input
        if (document.activeElement.tagName === 'INPUT') return;
        
        if (e.key.match(/^[a-zA-Z]$/)) {
            const letter = e.key.toUpperCase();
            const btn = document.getElementById(`key-${letter}`);
            if (btn && !btn.disabled) {
                btn.click();
            }
        }
    });
}

// Global functions for template interaction
window.sendGuess = function(letter) {
    if(ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ action: 'guess', letter: letter }));
    }
};

// Debounce name updates to avoid sending a WebSocket message for every keystroke
let nameTimeout = null;
window.setPlayerName = function(name) {
    name = name.trim();
    if (name) {
        sessionStorage.setItem('cinematic_name', name);
        clearTimeout(nameTimeout);
        nameTimeout = setTimeout(() => {
            if(ws && ws.readyState === WebSocket.OPEN) {
                ws.send(JSON.stringify({ action: 'set_info', name: name }));
            }
        }, 300);
    }
};

window.setTeam = function(team) {
    if(ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ action: 'set_info', team: team }));
    }
};

window.startGame = function(btn) {
    btn.disabled = true;
    btn.textContent = 'Waiting for others...';
    if(ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ action: 'start_game' }));
    }
};

window.playAgain = function() {
    const newRoomCode = Math.random().toString(36).substring(2, 8).toUpperCase();
    window.location.href = `/room/${newRoomCode}/${window.location.search}`;
};

window.toggleDropdown = function(id, event) {
    if (event) event.stopPropagation();
    const menu = document.getElementById(`menu-${id}`);
    if (!menu) return;
    const isHidden = menu.classList.contains('hidden');
    document.querySelectorAll('.dropdown-menu').forEach(m => m.classList.add('hidden'));
    if (isHidden) {
        menu.classList.remove('hidden');
    }
};

window.changeSetting = function(param, value) {
    const params = new URLSearchParams(window.location.search);
    params.set(param, value);
    const newRoomCode = Math.random().toString(36).substring(2, 8).toUpperCase();
    window.location.href = `/room/${newRoomCode}/?${params.toString()}`;
};

window.handleBackspace = function() {
    const bsBtn = document.querySelector('.key-backspace');
    if (bsBtn) {
        bsBtn.classList.add('key-active');
        setTimeout(() => bsBtn.classList.remove('key-active'), 120);
    }
};

document.addEventListener('click', (e) => {
    if (!e.target.closest('.control-dropdown')) {
        document.querySelectorAll('.dropdown-menu').forEach(m => m.classList.add('hidden'));
    }
});

