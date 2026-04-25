document.addEventListener('DOMContentLoaded', () => {
    const modeToggle = document.getElementById('mode-toggle');
    const refreshBtn = document.getElementById('refresh-btn');
    const logsBody = document.getElementById('logs-body');
    
    let lastLogId = 0;
    let initialLoad = true;

    // Fetch initial mode
    fetch('/api/mode')
        .then(response => response.json())
        .then(data => {
            modeToggle.checked = data.mode === 'Exit';
        })
        .catch(err => console.error("Error fetching mode:", err));

    // Handle mode toggle
    modeToggle.addEventListener('change', (e) => {
        const mode = e.target.checked ? 'Exit' : 'Entry';
        fetch('/api/mode', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify({ mode: mode })
        })
        .then(response => response.json())
        .then(data => console.log("Mode updated to:", data.mode))
        .catch(err => {
            console.error("Error updating mode:", err);
            // Revert on failure
            e.target.checked = !e.target.checked;
        });
    });

    // Format date string
    function formatTime(dateString) {
        const date = new Date(dateString);
        return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }) + 
               ' <span style="opacity: 0.5; font-size: 0.8em">' + 
               date.toLocaleDateString([], { month: 'short', day: 'numeric' }) + '</span>';
    }

    // Render a single row
    function createRow(log, isNew = false) {
        const tr = document.createElement('tr');
        if (isNew && !initialLoad) {
            tr.classList.add('new-row');
        }
        
        tr.innerHTML = `
            <td><span class="plate-badge">${log.plate_number}</span></td>
            <td><span style="font-weight: 600; color: #fff;">${log.vehicle_type}</span></td>
            <td><span class="type-badge ${log.log_type.toLowerCase()}">${log.log_type}</span></td>
            <td class="time-text">${formatTime(log.timestamp)}</td>
        `;
        return tr;
    }

    // Fetch logs
    function fetchLogs() {
        // Add spin animation to refresh button
        refreshBtn.style.animation = 'spin 1s linear infinite';
        
        fetch('/api/logs?limit=20')
            .then(response => response.json())
            .then(logs => {
                if (logs.length === 0) return;
                
                // If it's the first load, clear and render all
                if (initialLoad) {
                    logsBody.innerHTML = '';
                    logs.forEach(log => {
                        logsBody.appendChild(createRow(log));
                    });
                    lastLogId = logs[0].id;
                    initialLoad = false;
                } else {
                    // Find new logs
                    const newLogs = logs.filter(log => log.id > lastLogId);
                    if (newLogs.length > 0) {
                        // Insert new logs at the top
                        newLogs.reverse().forEach(log => {
                            logsBody.insertBefore(createRow(log, true), logsBody.firstChild);
                        });
                        lastLogId = newLogs[newLogs.length - 1].id;
                        
                        // Keep only top 50
                        while (logsBody.children.length > 50) {
                            logsBody.removeChild(logsBody.lastChild);
                        }
                    }
                }
            })
            .catch(err => console.error("Error fetching logs:", err))
            .finally(() => {
                // Remove spin animation
                setTimeout(() => {
                    refreshBtn.style.animation = 'none';
                }, 500);
            });
    }

    // Add spin keyframe dynamically
    const style = document.createElement('style');
    style.innerHTML = `
        @keyframes spin {
            100% { transform: rotate(360deg); }
        }
    `;
    document.head.appendChild(style);

    refreshBtn.addEventListener('click', fetchLogs);

    // Auto-refresh every 3 seconds
    fetchLogs();
    setInterval(fetchLogs, 3000);
    
    // Ensure video feed src is set correctly
    const videoFeed = document.getElementById('video-feed');
    if (videoFeed) {
        videoFeed.src = "/video_feed";
    }
});
