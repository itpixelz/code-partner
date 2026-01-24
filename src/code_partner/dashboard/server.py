"""Web dashboard server with full task management UI."""

import json
import logging
import threading
import time
import subprocess
from datetime import datetime
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse, parse_qs

from ..core.task_queue import TaskQueue
from ..config.settings import load_settings
from ..models.task import TaskStatus, TaskType, Priority

logger = logging.getLogger("code_partner.dashboard")

# Global state for real-time updates
_dashboard_state = {
    "logs": [],
    "current_task": None,
    "stats": {},
    "last_update": None,
    "running": False,
}


def update_dashboard_state(
    logs: Optional[list] = None,
    current_task: Optional[str] = None,
    stats: Optional[dict] = None,
    running: Optional[bool] = None,
) -> None:
    """Update dashboard state for real-time display."""
    global _dashboard_state

    if logs is not None:
        _dashboard_state["logs"].extend(logs)
        _dashboard_state["logs"] = _dashboard_state["logs"][-100:]

    if current_task is not None:
        _dashboard_state["current_task"] = current_task

    if stats is not None:
        _dashboard_state["stats"] = stats

    if running is not None:
        _dashboard_state["running"] = running

    _dashboard_state["last_update"] = datetime.utcnow().isoformat()


def add_log(message: str, level: str = "INFO") -> None:
    """Add a log entry to the dashboard."""
    entry = {
        "timestamp": datetime.utcnow().isoformat(),
        "level": level,
        "message": message,
    }
    update_dashboard_state(logs=[entry])


class DashboardHandler(BaseHTTPRequestHandler):
    """HTTP request handler for the dashboard."""

    def log_message(self, format, *args):
        """Suppress default logging."""
        pass

    def _send_response(self, content: str, content_type: str = "text/html", status: int = 200):
        """Send HTTP response."""
        self.send_response(status)
        self.send_header("Content-type", content_type)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(content.encode())

    def _send_json(self, data: dict, status: int = 200):
        """Send JSON response."""
        self._send_response(json.dumps(data), "application/json", status)

    def do_OPTIONS(self):
        """Handle CORS preflight."""
        self._send_response("")

    def do_GET(self):
        """Handle GET requests."""
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/" or path == "/index.html":
            self._serve_dashboard()
        elif path == "/api/status":
            self._api_status()
        elif path == "/api/tasks":
            self._api_tasks()
        elif path == "/api/task":
            self._api_task_detail(parse_qs(parsed.query))
        elif path == "/api/logs":
            self._api_logs()
        elif path == "/api/state":
            self._api_state()
        elif path == "/api/analyze":
            self._api_analyze(parse_qs(parsed.query))
        else:
            self._send_response("Not Found", status=404)

    def do_POST(self):
        """Handle POST requests."""
        parsed = urlparse(self.path)
        path = parsed.path

        content_length = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(content_length).decode() if content_length > 0 else "{}"

        try:
            data = json.loads(body) if body else {}
        except json.JSONDecodeError:
            self._send_json({"error": "Invalid JSON"}, 400)
            return

        if path == "/api/tasks":
            self._api_create_task(data)
        elif path == "/api/tasks/run":
            self._api_run_tasks(data)
        elif path == "/api/tasks/reset":
            self._api_reset_task(data)
        elif path == "/api/tasks/update":
            self._api_update_task(data)
        elif path == "/api/generate":
            self._api_generate_tasks(data)
        else:
            self._send_response("Not Found", status=404)

    def do_DELETE(self):
        """Handle DELETE requests."""
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        if path == "/api/tasks":
            self._api_delete_task(query)
        else:
            self._send_response("Not Found", status=404)

    def _serve_dashboard(self):
        """Serve the main dashboard HTML."""
        html = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Code Partner Dashboard</title>
    <style>
        * { box-sizing: border-box; margin: 0; padding: 0; }
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: #0d1117;
            color: #c9d1d9;
            min-height: 100vh;
        }
        .header {
            background: #161b22;
            border-bottom: 1px solid #30363d;
            padding: 15px 20px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            position: sticky;
            top: 0;
            z-index: 100;
        }
        .header h1 { color: #58a6ff; font-size: 1.3em; }
        .header-actions { display: flex; gap: 10px; }
        .container { max-width: 1600px; margin: 0 auto; padding: 20px; }

        /* Tabs */
        .tabs {
            display: flex;
            gap: 5px;
            margin-bottom: 20px;
            border-bottom: 1px solid #30363d;
            padding-bottom: 10px;
        }
        .tab {
            padding: 10px 20px;
            background: transparent;
            border: none;
            color: #8b949e;
            cursor: pointer;
            border-radius: 6px 6px 0 0;
            font-size: 0.95em;
        }
        .tab:hover { color: #c9d1d9; background: #21262d; }
        .tab.active { color: #58a6ff; background: #21262d; border-bottom: 2px solid #58a6ff; }
        .tab-content { display: none; }
        .tab-content.active { display: block; }

        /* Cards */
        .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 20px; }
        .card {
            background: #161b22;
            border: 1px solid #30363d;
            border-radius: 8px;
            padding: 20px;
        }
        .card h2 { color: #58a6ff; font-size: 1em; margin-bottom: 15px; display: flex; align-items: center; gap: 8px; }
        .card-full { grid-column: 1 / -1; }

        /* Stats */
        .stat-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; }
        .stat {
            background: #21262d;
            padding: 15px;
            border-radius: 6px;
            text-align: center;
        }
        .stat-value { font-size: 1.8em; font-weight: bold; }
        .stat-label { color: #8b949e; font-size: 0.85em; margin-top: 5px; }
        .completed { color: #3fb950; }
        .failed { color: #f85149; }
        .pending { color: #8b949e; }
        .in-progress { color: #d29922; }

        /* Buttons */
        .btn {
            padding: 8px 16px;
            border: none;
            border-radius: 6px;
            cursor: pointer;
            font-size: 0.9em;
            font-weight: 500;
            transition: all 0.2s;
        }
        .btn-primary { background: #238636; color: white; }
        .btn-primary:hover { background: #2ea043; }
        .btn-secondary { background: #21262d; color: #c9d1d9; border: 1px solid #30363d; }
        .btn-secondary:hover { background: #30363d; }
        .btn-danger { background: #da3633; color: white; }
        .btn-danger:hover { background: #f85149; }
        .btn-sm { padding: 5px 10px; font-size: 0.8em; }
        .btn:disabled { opacity: 0.5; cursor: not-allowed; }

        /* Task List */
        .task-list { max-height: 500px; overflow-y: auto; }
        .task-item {
            padding: 12px 15px;
            border: 1px solid #30363d;
            border-radius: 6px;
            margin-bottom: 8px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            background: #0d1117;
            transition: all 0.2s;
        }
        .task-item:hover { border-color: #58a6ff; }
        .task-item.selected { border-color: #58a6ff; background: #161b22; }
        .task-info { flex: 1; }
        .task-id { font-family: monospace; color: #58a6ff; font-weight: 600; }
        .task-goal { color: #8b949e; font-size: 0.85em; margin-top: 4px; max-width: 400px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
        .task-meta { display: flex; gap: 8px; margin-top: 6px; }
        .badge {
            padding: 2px 8px;
            border-radius: 4px;
            font-size: 0.75em;
            font-weight: 500;
        }
        .badge-type { background: #21262d; color: #8b949e; }
        .badge-priority-critical { background: #f85149; color: white; }
        .badge-priority-high { background: #d29922; color: white; }
        .badge-priority-medium { background: #30363d; color: #c9d1d9; }
        .badge-priority-low { background: #21262d; color: #8b949e; }
        .status-badge {
            padding: 4px 10px;
            border-radius: 4px;
            font-size: 0.8em;
            font-weight: 600;
        }
        .status-completed { background: #238636; color: white; }
        .status-failed, .status-escalated { background: #da3633; color: white; }
        .status-pending { background: #30363d; color: #c9d1d9; }
        .status-in_progress { background: #9e6a03; color: white; }
        .task-actions { display: flex; gap: 5px; }

        /* Forms */
        .form-group { margin-bottom: 15px; }
        .form-group label { display: block; margin-bottom: 5px; color: #8b949e; font-size: 0.9em; }
        .form-control {
            width: 100%;
            padding: 10px;
            background: #0d1117;
            border: 1px solid #30363d;
            border-radius: 6px;
            color: #c9d1d9;
            font-size: 0.95em;
        }
        .form-control:focus { outline: none; border-color: #58a6ff; }
        textarea.form-control { min-height: 80px; resize: vertical; }
        select.form-control { cursor: pointer; }
        .form-row { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 15px; }

        /* Modal */
        .modal-overlay {
            display: none;
            position: fixed;
            top: 0;
            left: 0;
            right: 0;
            bottom: 0;
            background: rgba(0,0,0,0.7);
            z-index: 1000;
            justify-content: center;
            align-items: center;
        }
        .modal-overlay.active { display: flex; }
        .modal {
            background: #161b22;
            border: 1px solid #30363d;
            border-radius: 12px;
            padding: 25px;
            width: 90%;
            max-width: 600px;
            max-height: 90vh;
            overflow-y: auto;
        }
        .modal h3 { color: #58a6ff; margin-bottom: 20px; }
        .modal-actions { display: flex; justify-content: flex-end; gap: 10px; margin-top: 20px; }

        /* Logs */
        .log-container {
            background: #0d1117;
            border: 1px solid #30363d;
            border-radius: 6px;
            padding: 10px;
            max-height: 300px;
            overflow-y: auto;
            font-family: 'Monaco', 'Menlo', monospace;
            font-size: 0.8em;
        }
        .log-entry { padding: 4px 0; border-bottom: 1px solid #21262d; }
        .log-time { color: #6e7681; margin-right: 10px; }
        .log-INFO { color: #58a6ff; }
        .log-WARNING { color: #d29922; }
        .log-ERROR { color: #f85149; }

        /* Current task */
        .current-task-box {
            background: linear-gradient(135deg, #21262d 0%, #161b22 100%);
            border: 1px solid #30363d;
            border-radius: 8px;
            padding: 20px;
            text-align: center;
        }
        .current-task-label { color: #8b949e; font-size: 0.9em; margin-bottom: 8px; }
        .current-task-id { color: #58a6ff; font-family: monospace; font-size: 1.3em; font-weight: 600; }
        .pulse { animation: pulse 2s infinite; }
        @keyframes pulse {
            0%, 100% { opacity: 1; }
            50% { opacity: 0.5; }
        }

        /* Cost display */
        .cost-display {
            font-size: 1.8em;
            color: #3fb950;
            text-align: center;
            padding: 15px;
            font-weight: 600;
        }

        /* Task detail panel */
        .detail-panel {
            background: #161b22;
            border: 1px solid #30363d;
            border-radius: 8px;
            padding: 20px;
        }
        .detail-panel h3 { color: #58a6ff; margin-bottom: 15px; }
        .detail-row { display: flex; margin-bottom: 10px; }
        .detail-label { color: #8b949e; width: 120px; flex-shrink: 0; }
        .detail-value { color: #c9d1d9; }

        /* Empty state */
        .empty-state {
            text-align: center;
            padding: 40px;
            color: #8b949e;
        }
        .empty-state-icon { font-size: 3em; margin-bottom: 15px; }

        /* Filters */
        .filters {
            display: flex;
            gap: 10px;
            margin-bottom: 15px;
            flex-wrap: wrap;
        }
        .filter-chip {
            padding: 5px 12px;
            background: #21262d;
            border: 1px solid #30363d;
            border-radius: 20px;
            font-size: 0.85em;
            cursor: pointer;
            transition: all 0.2s;
        }
        .filter-chip:hover, .filter-chip.active { border-color: #58a6ff; color: #58a6ff; }

        /* Progress bar */
        .progress-bar {
            height: 6px;
            background: #21262d;
            border-radius: 3px;
            overflow: hidden;
            margin-top: 15px;
        }
        .progress-fill {
            height: 100%;
            background: linear-gradient(90deg, #238636, #3fb950);
            transition: width 0.3s ease;
        }

        /* Responsive */
        @media (max-width: 768px) {
            .stat-grid { grid-template-columns: repeat(2, 1fr); }
            .header { flex-direction: column; gap: 10px; }
            .task-item { flex-direction: column; align-items: flex-start; gap: 10px; }
            .task-actions { width: 100%; justify-content: flex-end; }
        }
    </style>
</head>
<body>
    <div class="header">
        <h1>🤖 Code Partner</h1>
        <div class="header-actions">
            <button class="btn btn-secondary" onclick="openModal('generate-modal')">✨ Generate Tasks</button>
            <button class="btn btn-primary" onclick="openModal('create-modal')">+ New Task</button>
            <button class="btn btn-primary" id="run-btn" onclick="runTasks()">▶ Run Tasks</button>
        </div>
    </div>

    <div class="container">
        <div class="tabs">
            <button class="tab active" onclick="switchTab('overview')">📊 Overview</button>
            <button class="tab" onclick="switchTab('tasks')">📋 Tasks</button>
            <button class="tab" onclick="switchTab('logs')">📝 Logs</button>
        </div>

        <!-- Overview Tab -->
        <div id="tab-overview" class="tab-content active">
            <div class="grid">
                <div class="card">
                    <h2>📈 Statistics</h2>
                    <div class="stat-grid">
                        <div class="stat">
                            <div class="stat-value completed" id="stat-completed">0</div>
                            <div class="stat-label">Completed</div>
                        </div>
                        <div class="stat">
                            <div class="stat-value pending" id="stat-pending">0</div>
                            <div class="stat-label">Pending</div>
                        </div>
                        <div class="stat">
                            <div class="stat-value in-progress" id="stat-in-progress">0</div>
                            <div class="stat-label">Running</div>
                        </div>
                        <div class="stat">
                            <div class="stat-value failed" id="stat-failed">0</div>
                            <div class="stat-label">Failed</div>
                        </div>
                    </div>
                    <div class="progress-bar">
                        <div class="progress-fill" id="progress-fill" style="width: 0%"></div>
                    </div>
                </div>

                <div class="card">
                    <h2>🎯 Current Task</h2>
                    <div class="current-task-box">
                        <div class="current-task-label">Now Processing</div>
                        <div class="current-task-id" id="current-task">Idle</div>
                    </div>
                    <div class="cost-display">
                        $<span id="total-cost">0.0000</span>
                    </div>
                </div>

                <div class="card card-full">
                    <h2>📋 Recent Tasks</h2>
                    <div class="task-list" id="recent-tasks">
                        <div class="empty-state">
                            <div class="empty-state-icon">📭</div>
                            <p>No tasks yet</p>
                        </div>
                    </div>
                </div>
            </div>
        </div>

        <!-- Tasks Tab -->
        <div id="tab-tasks" class="tab-content">
            <div class="filters">
                <span class="filter-chip active" data-filter="all" onclick="filterTasks('all')">All</span>
                <span class="filter-chip" data-filter="pending" onclick="filterTasks('pending')">Pending</span>
                <span class="filter-chip" data-filter="completed" onclick="filterTasks('completed')">Completed</span>
                <span class="filter-chip" data-filter="failed" onclick="filterTasks('failed')">Failed</span>
            </div>
            <div class="grid">
                <div class="card" style="grid-column: span 2;">
                    <h2>📋 All Tasks <span id="task-count" style="color: #8b949e; font-weight: normal;"></span></h2>
                    <div class="task-list" id="all-tasks"></div>
                </div>
                <div class="card">
                    <h2>📄 Task Details</h2>
                    <div id="task-detail" class="detail-panel">
                        <div class="empty-state">
                            <p>Select a task to view details</p>
                        </div>
                    </div>
                </div>
            </div>
        </div>

        <!-- Logs Tab -->
        <div id="tab-logs" class="tab-content">
            <div class="card">
                <h2>📝 Execution Logs</h2>
                <div class="log-container" id="log-container">
                    <div class="empty-state">Waiting for logs...</div>
                </div>
            </div>
        </div>
    </div>

    <!-- Create Task Modal -->
    <div class="modal-overlay" id="create-modal">
        <div class="modal">
            <h3>Create New Task</h3>
            <form id="create-form" onsubmit="createTask(event)">
                <div class="form-group">
                    <label>Task ID</label>
                    <input type="text" class="form-control" id="task-id" placeholder="my-task-id" required pattern="[a-z0-9-]+">
                </div>
                <div class="form-group">
                    <label>Goal / Description</label>
                    <textarea class="form-control" id="task-goal" placeholder="What should be accomplished?" required></textarea>
                </div>
                <div class="form-row">
                    <div class="form-group">
                        <label>Type</label>
                        <select class="form-control" id="task-type">
                            <option value="feature">Feature</option>
                            <option value="fix">Fix</option>
                            <option value="refactor">Refactor</option>
                            <option value="test">Test</option>
                            <option value="docs">Docs</option>
                        </select>
                    </div>
                    <div class="form-group">
                        <label>Priority</label>
                        <select class="form-control" id="task-priority">
                            <option value="medium">Medium</option>
                            <option value="critical">Critical</option>
                            <option value="high">High</option>
                            <option value="low">Low</option>
                        </select>
                    </div>
                </div>
                <div class="form-group">
                    <label>Files (comma-separated)</label>
                    <input type="text" class="form-control" id="task-files" placeholder="src/module.py, src/utils.py">
                </div>
                <div class="form-group">
                    <label>Directories (comma-separated)</label>
                    <input type="text" class="form-control" id="task-dirs" placeholder="src/" value="src/">
                </div>
                <div class="modal-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal('create-modal')">Cancel</button>
                    <button type="submit" class="btn btn-primary">Create Task</button>
                </div>
            </form>
        </div>
    </div>

    <!-- Generate Tasks Modal -->
    <div class="modal-overlay" id="generate-modal">
        <div class="modal">
            <h3>✨ Generate Tasks with AI</h3>
            <form id="generate-form" onsubmit="generateTasks(event)">
                <div class="form-group">
                    <label>What do you want to accomplish?</label>
                    <textarea class="form-control" id="generate-goal" placeholder="e.g., Add user authentication with JWT tokens" required style="min-height: 100px;"></textarea>
                </div>
                <div class="form-row">
                    <div class="form-group">
                        <label>Number of Tasks</label>
                        <select class="form-control" id="generate-count">
                            <option value="3">3 tasks</option>
                            <option value="5" selected>5 tasks</option>
                            <option value="10">10 tasks</option>
                        </select>
                    </div>
                </div>
                <div class="modal-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal('generate-modal')">Cancel</button>
                    <button type="submit" class="btn btn-primary" id="generate-btn">Generate Tasks</button>
                </div>
            </form>
        </div>
    </div>

    <script>
        let currentFilter = 'all';
        let selectedTaskId = null;
        let allTasks = [];

        // Tab switching
        function switchTab(tabName) {
            document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
            document.querySelectorAll('.tab-content').forEach(t => t.classList.remove('active'));
            document.querySelector(`[onclick="switchTab('${tabName}')"]`).classList.add('active');
            document.getElementById(`tab-${tabName}`).classList.add('active');
        }

        // Modal functions
        function openModal(id) {
            document.getElementById(id).classList.add('active');
        }
        function closeModal(id) {
            document.getElementById(id).classList.remove('active');
        }

        // Filter tasks
        function filterTasks(filter) {
            currentFilter = filter;
            document.querySelectorAll('.filter-chip').forEach(c => c.classList.remove('active'));
            document.querySelector(`[data-filter="${filter}"]`).classList.add('active');
            renderTasks();
        }

        // Render task list
        function renderTasks() {
            let filtered = allTasks;
            if (currentFilter !== 'all') {
                if (currentFilter === 'failed') {
                    filtered = allTasks.filter(t => t.status === 'failed' || t.status === 'escalated');
                } else {
                    filtered = allTasks.filter(t => t.status === currentFilter);
                }
            }

            const container = document.getElementById('all-tasks');
            document.getElementById('task-count').textContent = `(${filtered.length})`;

            if (filtered.length === 0) {
                container.innerHTML = '<div class="empty-state"><div class="empty-state-icon">📭</div><p>No tasks found</p></div>';
                return;
            }

            container.innerHTML = filtered.map(task => `
                <div class="task-item ${selectedTaskId === task.id ? 'selected' : ''}" onclick="selectTask('${task.id}')">
                    <div class="task-info">
                        <div class="task-id">${task.id}</div>
                        <div class="task-goal">${task.goal}</div>
                        <div class="task-meta">
                            <span class="badge badge-type">${task.type}</span>
                            <span class="badge badge-priority-${task.priority}">${task.priority}</span>
                            ${task.cost > 0 ? `<span class="badge" style="background:#238636;color:white;">$${task.cost.toFixed(4)}</span>` : ''}
                        </div>
                    </div>
                    <div class="task-actions">
                        <span class="status-badge status-${task.status}">${task.status}</span>
                        ${task.status === 'pending' ? `<button class="btn btn-sm btn-primary" onclick="event.stopPropagation(); runSingleTask('${task.id}')">▶</button>` : ''}
                        ${task.status === 'failed' || task.status === 'escalated' ? `<button class="btn btn-sm btn-secondary" onclick="event.stopPropagation(); resetTask('${task.id}')">↺</button>` : ''}
                        <button class="btn btn-sm btn-danger" onclick="event.stopPropagation(); deleteTask('${task.id}')">×</button>
                    </div>
                </div>
            `).join('');
        }

        // Select task for detail view
        async function selectTask(taskId) {
            selectedTaskId = taskId;
            renderTasks();

            try {
                const response = await fetch(`/api/task?id=${taskId}`);
                const task = await response.json();

                document.getElementById('task-detail').innerHTML = `
                    <div class="detail-row"><span class="detail-label">ID:</span><span class="detail-value" style="color:#58a6ff;font-family:monospace;">${task.id}</span></div>
                    <div class="detail-row"><span class="detail-label">Status:</span><span class="detail-value"><span class="status-badge status-${task.status}">${task.status}</span></span></div>
                    <div class="detail-row"><span class="detail-label">Type:</span><span class="detail-value">${task.type}</span></div>
                    <div class="detail-row"><span class="detail-label">Priority:</span><span class="detail-value">${task.priority}</span></div>
                    <div class="detail-row"><span class="detail-label">Goal:</span><span class="detail-value">${task.goal}</span></div>
                    ${task.files && task.files.length > 0 ? `<div class="detail-row"><span class="detail-label">Files:</span><span class="detail-value">${task.files.join(', ')}</span></div>` : ''}
                    ${task.cost > 0 ? `<div class="detail-row"><span class="detail-label">Cost:</span><span class="detail-value" style="color:#3fb950;">$${task.cost.toFixed(4)}</span></div>` : ''}
                    ${task.error ? `<div class="detail-row"><span class="detail-label">Error:</span><span class="detail-value" style="color:#f85149;">${task.error.substring(0, 200)}...</span></div>` : ''}
                    <div style="margin-top: 15px; display: flex; gap: 10px;">
                        ${task.status === 'pending' ? `<button class="btn btn-primary btn-sm" onclick="runSingleTask('${task.id}')">▶ Run</button>` : ''}
                        ${task.status === 'failed' || task.status === 'escalated' ? `<button class="btn btn-secondary btn-sm" onclick="resetTask('${task.id}')">↺ Reset</button>` : ''}
                        <button class="btn btn-danger btn-sm" onclick="deleteTask('${task.id}')">Delete</button>
                    </div>
                `;
            } catch (e) {
                console.error('Failed to fetch task details', e);
            }
        }

        // API functions
        async function createTask(e) {
            e.preventDefault();
            const task = {
                id: document.getElementById('task-id').value,
                goal: document.getElementById('task-goal').value,
                type: document.getElementById('task-type').value,
                priority: document.getElementById('task-priority').value,
                files: document.getElementById('task-files').value.split(',').map(f => f.trim()).filter(f => f),
                directories: document.getElementById('task-dirs').value.split(',').map(d => d.trim()).filter(d => d),
            };

            try {
                const response = await fetch('/api/tasks', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify(task)
                });
                const result = await response.json();
                if (result.success) {
                    closeModal('create-modal');
                    document.getElementById('create-form').reset();
                    updateDashboard();
                } else {
                    alert('Error: ' + result.error);
                }
            } catch (e) {
                alert('Failed to create task');
            }
        }

        async function generateTasks(e) {
            e.preventDefault();
            const btn = document.getElementById('generate-btn');
            btn.disabled = true;
            btn.textContent = 'Generating...';

            try {
                const response = await fetch('/api/generate', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({
                        goal: document.getElementById('generate-goal').value,
                        count: parseInt(document.getElementById('generate-count').value)
                    })
                });
                const result = await response.json();
                if (result.success) {
                    closeModal('generate-modal');
                    document.getElementById('generate-form').reset();
                    alert(`Generated ${result.count} tasks!`);
                    updateDashboard();
                } else {
                    alert('Error: ' + result.error);
                }
            } catch (e) {
                alert('Failed to generate tasks');
            } finally {
                btn.disabled = false;
                btn.textContent = 'Generate Tasks';
            }
        }

        async function runTasks() {
            const btn = document.getElementById('run-btn');
            btn.disabled = true;
            btn.textContent = '⏳ Running...';

            try {
                await fetch('/api/tasks/run', {method: 'POST'});
            } catch (e) {
                console.error('Failed to start run', e);
            }

            setTimeout(() => {
                btn.disabled = false;
                btn.textContent = '▶ Run Tasks';
            }, 2000);
        }

        async function runSingleTask(taskId) {
            try {
                await fetch('/api/tasks/run', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({task_id: taskId})
                });
            } catch (e) {
                alert('Failed to run task');
            }
        }

        async function resetTask(taskId) {
            try {
                await fetch('/api/tasks/reset', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({task_id: taskId})
                });
                updateDashboard();
            } catch (e) {
                alert('Failed to reset task');
            }
        }

        async function deleteTask(taskId) {
            if (!confirm(`Delete task "${taskId}"?`)) return;
            try {
                await fetch(`/api/tasks?id=${taskId}`, {method: 'DELETE'});
                if (selectedTaskId === taskId) {
                    selectedTaskId = null;
                    document.getElementById('task-detail').innerHTML = '<div class="empty-state"><p>Select a task to view details</p></div>';
                }
                updateDashboard();
            } catch (e) {
                alert('Failed to delete task');
            }
        }

        // Update dashboard
        async function updateDashboard() {
            try {
                // Fetch status
                const statusRes = await fetch('/api/status');
                const status = await statusRes.json();

                document.getElementById('stat-completed').textContent = status.completed || 0;
                document.getElementById('stat-pending').textContent = status.pending || 0;
                document.getElementById('stat-failed').textContent = (status.failed || 0) + (status.escalated || 0);
                document.getElementById('stat-in-progress').textContent = status.in_progress || 0;

                const total = (status.completed || 0) + (status.pending || 0) + (status.failed || 0) + (status.escalated || 0) + (status.in_progress || 0);
                const progress = total > 0 ? ((status.completed || 0) / total * 100) : 0;
                document.getElementById('progress-fill').style.width = progress + '%';

                // Fetch state
                const stateRes = await fetch('/api/state');
                const state = await stateRes.json();

                const currentTaskEl = document.getElementById('current-task');
                currentTaskEl.textContent = state.current_task || 'Idle';
                currentTaskEl.classList.toggle('pulse', !!state.current_task);

                document.getElementById('total-cost').textContent = (state.stats?.total_cost_usd || 0).toFixed(4);

                // Fetch tasks
                const tasksRes = await fetch('/api/tasks');
                const tasksData = await tasksRes.json();
                allTasks = tasksData.tasks || [];
                renderTasks();

                // Recent tasks (last 5)
                const recentTasks = allTasks.slice(0, 5);
                const recentContainer = document.getElementById('recent-tasks');
                if (recentTasks.length === 0) {
                    recentContainer.innerHTML = '<div class="empty-state"><div class="empty-state-icon">📭</div><p>No tasks yet</p></div>';
                } else {
                    recentContainer.innerHTML = recentTasks.map(task => `
                        <div class="task-item">
                            <div class="task-info">
                                <div class="task-id">${task.id}</div>
                                <div class="task-goal">${task.goal}</div>
                            </div>
                            <span class="status-badge status-${task.status}">${task.status}</span>
                        </div>
                    `).join('');
                }

                // Fetch logs
                const logsRes = await fetch('/api/logs');
                const logsData = await logsRes.json();
                const logContainer = document.getElementById('log-container');
                const logs = logsData.logs || [];

                if (logs.length === 0) {
                    logContainer.innerHTML = '<div class="empty-state">Waiting for logs...</div>';
                } else {
                    logContainer.innerHTML = logs.slice(-100).map(log => `
                        <div class="log-entry">
                            <span class="log-time">${log.timestamp?.split('T')[1]?.split('.')[0] || ''}</span>
                            <span class="log-${log.level}">[${log.level}]</span>
                            ${log.message}
                        </div>
                    `).join('');
                    logContainer.scrollTop = logContainer.scrollHeight;
                }
            } catch (e) {
                console.error('Failed to update dashboard', e);
            }
        }

        // Initial load and auto-refresh
        updateDashboard();
        setInterval(updateDashboard, 2000);
    </script>
</body>
</html>
"""
        self._send_response(html)

    def _api_status(self):
        """Return task queue status."""
        try:
            settings = load_settings()
            queue = TaskQueue(settings.tasks_file)
            stats = queue.get_stats()
            self._send_json(stats)
        except Exception as e:
            self._send_json({"error": str(e)}, 500)

    def _api_tasks(self):
        """Return all tasks."""
        try:
            settings = load_settings()
            queue = TaskQueue(settings.tasks_file)
            tasks = [
                {
                    "id": task.id,
                    "type": task.type.value,
                    "status": task.status.value,
                    "priority": task.priority.value,
                    "goal": task.goal[:150],
                    "cost": task.metadata.total_cost_usd,
                }
                for task in queue.iter_all()
            ]
            self._send_json({"tasks": tasks})
        except Exception as e:
            self._send_json({"error": str(e)}, 500)

    def _api_task_detail(self, query):
        """Return details of a specific task."""
        try:
            task_id = query.get('id', [None])[0]
            if not task_id:
                self._send_json({"error": "Missing task ID"}, 400)
                return

            settings = load_settings()
            queue = TaskQueue(settings.tasks_file)
            task = queue.get(task_id)

            self._send_json({
                "id": task.id,
                "type": task.type.value,
                "status": task.status.value,
                "priority": task.priority.value,
                "goal": task.goal,
                "files": task.scope.files,
                "directories": task.scope.directories,
                "constraints": task.constraints,
                "done_when": task.done_when,
                "cost": task.metadata.total_cost_usd,
                "error": task.metadata.last_error,
                "attempts": task.metadata.attempts,
            })
        except Exception as e:
            self._send_json({"error": str(e)}, 500)

    def _api_logs(self):
        """Return recent logs."""
        self._send_json({"logs": _dashboard_state["logs"]})

    def _api_state(self):
        """Return current dashboard state."""
        self._send_json(_dashboard_state)

    def _api_analyze(self, query):
        """Analyze a task with intelligence layer."""
        try:
            from ..core.intelligence import IntelligentSupervisor

            task_id = query.get('id', [None])[0]
            settings = load_settings()
            queue = TaskQueue(settings.tasks_file)

            intelligence = IntelligentSupervisor(settings.project_root)

            if task_id:
                task = queue.get(task_id)
                insight = intelligence.analyze_task(task)
                self._send_json({
                    "complexity": insight.complexity,
                    "recommended_model": insight.recommended_model,
                    "estimated_files": insight.estimated_files,
                    "potential_risks": insight.potential_risks,
                    "suggested_approach": insight.suggested_approach,
                })
            else:
                self._send_json({"error": "Missing task ID"}, 400)
        except Exception as e:
            self._send_json({"error": str(e)}, 500)

    def _api_create_task(self, data):
        """Create a new task."""
        try:
            settings = load_settings()

            task_data = {
                "id": data.get("id"),
                "type": data.get("type", "feature"),
                "status": "pending",
                "priority": data.get("priority", "medium"),
                "goal": data.get("goal"),
                "scope": {
                    "files": data.get("files", []),
                    "directories": data.get("directories", ["src/"]),
                    "exclude": []
                },
                "constraints": data.get("constraints", []),
                "done_when": data.get("done_when", ["pytest passes"]),
                "validators": ["pytest"],
                "safety": "safe-auto",
                "max_retries": 3,
                "timeout_minutes": 10,
                "depends_on": data.get("depends_on", []),
                "metadata": {}
            }

            # Load and update tasks file
            if settings.tasks_file.exists():
                with open(settings.tasks_file, "r") as f:
                    file_data = json.load(f)
            else:
                file_data = {"version": "1.0", "tasks": []}

            # Check for duplicate
            existing_ids = {t["id"] for t in file_data.get("tasks", [])}
            if task_data["id"] in existing_ids:
                self._send_json({"error": f"Task '{task_data['id']}' already exists"}, 400)
                return

            file_data["tasks"].append(task_data)

            with open(settings.tasks_file, "w") as f:
                json.dump(file_data, f, indent=2)

            add_log(f"Created task: {task_data['id']}")
            self._send_json({"success": True, "id": task_data["id"]})

        except Exception as e:
            self._send_json({"error": str(e)}, 500)

    def _api_run_tasks(self, data):
        """Run tasks in background."""
        try:
            task_id = data.get("task_id")
            settings = load_settings()

            def run_in_background():
                try:
                    update_dashboard_state(running=True)
                    add_log("Starting task execution...")

                    cmd = ["python3", "-m", "code_partner", "run"]
                    if task_id:
                        cmd.extend(["-t", task_id])
                    else:
                        cmd.extend(["-n", "5"])  # Default to 5 tasks

                    result = subprocess.run(
                        cmd,
                        cwd=settings.project_root,
                        capture_output=True,
                        text=True,
                        timeout=600,
                    )

                    if result.returncode == 0:
                        add_log("Task execution completed")
                    else:
                        add_log(f"Task execution failed: {result.stderr[:200]}", "ERROR")

                except Exception as e:
                    add_log(f"Error: {str(e)}", "ERROR")
                finally:
                    update_dashboard_state(running=False, current_task=None)

            thread = threading.Thread(target=run_in_background, daemon=True)
            thread.start()

            self._send_json({"success": True, "message": "Tasks started"})

        except Exception as e:
            self._send_json({"error": str(e)}, 500)

    def _api_reset_task(self, data):
        """Reset a task to pending."""
        try:
            task_id = data.get("task_id")
            if not task_id:
                self._send_json({"error": "Missing task ID"}, 400)
                return

            settings = load_settings()
            queue = TaskQueue(settings.tasks_file)
            queue.update_status(task_id, TaskStatus.PENDING)

            add_log(f"Reset task: {task_id}")
            self._send_json({"success": True})

        except Exception as e:
            self._send_json({"error": str(e)}, 500)

    def _api_update_task(self, data):
        """Update a task."""
        try:
            task_id = data.get("task_id")
            if not task_id:
                self._send_json({"error": "Missing task ID"}, 400)
                return

            settings = load_settings()
            queue = TaskQueue(settings.tasks_file)

            if "status" in data:
                queue.update_status(task_id, TaskStatus(data["status"]))

            self._send_json({"success": True})

        except Exception as e:
            self._send_json({"error": str(e)}, 500)

    def _api_delete_task(self, query):
        """Delete a task."""
        try:
            task_id = query.get('id', [None])[0]
            if not task_id:
                self._send_json({"error": "Missing task ID"}, 400)
                return

            settings = load_settings()

            # Load, filter, and save
            with open(settings.tasks_file, "r") as f:
                data = json.load(f)

            data["tasks"] = [t for t in data["tasks"] if t["id"] != task_id]

            with open(settings.tasks_file, "w") as f:
                json.dump(data, f, indent=2)

            add_log(f"Deleted task: {task_id}")
            self._send_json({"success": True})

        except Exception as e:
            self._send_json({"error": str(e)}, 500)

    def _api_generate_tasks(self, data):
        """Generate tasks using Claude CLI."""
        try:
            import re
            goal = data.get("goal")
            count = data.get("count", 5)

            if not goal:
                self._send_json({"error": "Missing goal"}, 400)
                return

            settings = load_settings()

            add_log(f"Generating {count} tasks for: {goal[:50]}...")

            prompt = f"""Analyze this codebase and generate tasks in JSON format.

Goal: {goal}

Generate tasks as a JSON array. Each task should have this structure:
{{
  "id": "short-kebab-case-id",
  "type": "fix|feature|refactor|test|docs",
  "priority": "critical|high|medium|low",
  "goal": "Clear description of what to do",
  "scope": {{
    "files": ["specific/files/to/modify.py"],
    "directories": ["src/"],
    "exclude": []
  }},
  "constraints": ["Important constraints"],
  "done_when": ["Success criteria"],
  "validators": ["pytest"],
  "max_retries": 3,
  "timeout_minutes": 10,
  "depends_on": []
}}

IMPORTANT:
- Output ONLY valid JSON array, no markdown, no explanation
- Be specific about files to modify
- Create focused, atomic tasks
- Set realistic priorities

Generate {count} tasks."""

            result = subprocess.run(
                ["claude", "--print", "--output-format", "json", "--dangerously-skip-permissions"],
                input=prompt,
                text=True,
                capture_output=True,
                timeout=300,
                cwd=settings.project_root,
            )

            if result.returncode != 0:
                self._send_json({"error": f"Claude CLI failed: {result.stderr}"}, 500)
                return

            # Parse response
            try:
                response = json.loads(result.stdout)
                claude_output = response.get("result", "")
            except json.JSONDecodeError:
                claude_output = result.stdout

            # Extract JSON array
            json_match = re.search(r'\[[\s\S]*\]', claude_output)
            if not json_match:
                self._send_json({"error": "Could not find JSON in response"}, 500)
                return

            new_tasks = json.loads(json_match.group())

            # Add defaults and save
            for task in new_tasks:
                task.setdefault("status", "pending")
                task.setdefault("safety", "safe-auto")
                task.setdefault("metadata", {})

            if settings.tasks_file.exists():
                with open(settings.tasks_file, "r") as f:
                    file_data = json.load(f)
            else:
                file_data = {"version": "1.0", "tasks": []}

            existing_ids = {t["id"] for t in file_data.get("tasks", [])}
            added = 0

            for task in new_tasks:
                if task["id"] not in existing_ids:
                    file_data["tasks"].append(task)
                    added += 1

            with open(settings.tasks_file, "w") as f:
                json.dump(file_data, f, indent=2)

            add_log(f"Generated {added} tasks")
            self._send_json({"success": True, "count": added})

        except subprocess.TimeoutExpired:
            self._send_json({"error": "Claude CLI timed out"}, 500)
        except Exception as e:
            self._send_json({"error": str(e)}, 500)


class DashboardServer:
    """Dashboard HTTP server manager."""

    def __init__(self, host: str = "localhost", port: int = 8765):
        self.host = host
        self.port = port
        self.server: Optional[HTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    def start(self) -> str:
        """Start the dashboard server in a background thread."""
        self.server = HTTPServer((self.host, self.port), DashboardHandler)

        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self._thread.start()

        url = f"http://{self.host}:{self.port}"
        logger.info(f"Dashboard started at {url}")
        return url

    def stop(self):
        """Stop the dashboard server."""
        if self.server:
            self.server.shutdown()
            logger.info("Dashboard stopped")


class DashboardLogHandler(logging.Handler):
    """Logging handler that sends logs to the dashboard."""

    def emit(self, record):
        try:
            add_log(
                message=self.format(record),
                level=record.levelname,
            )
        except Exception:
            pass


def setup_dashboard_logging():
    """Add dashboard handler to code_partner loggers."""
    handler = DashboardLogHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))

    for logger_name in ["code_partner.supervisor", "code_partner.claude_invoker", "code_partner.validation"]:
        log = logging.getLogger(logger_name)
        log.addHandler(handler)


def run_dashboard_standalone(host: str = "localhost", port: int = 8765):
    """Run dashboard as standalone server."""
    server = DashboardServer(host, port)
    url = server.start()
    print(f"Dashboard running at {url}")
    print("Press Ctrl+C to stop")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        server.stop()


if __name__ == "__main__":
    run_dashboard_standalone()
