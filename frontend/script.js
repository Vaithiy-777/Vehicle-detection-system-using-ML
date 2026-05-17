document.addEventListener('DOMContentLoaded', () => {
    const modeToggle = document.getElementById('mode-toggle');
    const logsBody = document.getElementById('logs-body');
    const totalRecordsEl = document.getElementById('total-records');
    const metricTodayEl = document.getElementById('metric-today');
    const metricWeekEl = document.getElementById('metric-week');
    const exportBtn = document.getElementById('export-excel-btn');
    
    let allLogs = [];
    
    // Live Clock for Video Overlay
    function updateClock() {
        const now = new Date();
        const dateEl = document.getElementById('live-date');
        const timeEl = document.getElementById('live-time');
        
        if (dateEl && timeEl) {
            const dateOptions = { day: '2-digit', month: 'short', year: 'numeric' };
            const timeOptions = { hour: '2-digit', minute: '2-digit', hour12: true };
            
            dateEl.textContent = now.toLocaleDateString('en-GB', dateOptions).replace(/ /g, '/');
            timeEl.textContent = now.toLocaleTimeString('en-US', timeOptions);
        }
    }
    setInterval(updateClock, 1000);
    updateClock();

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

    // Format date and time
    function formatDateStr(dateString) {
        const date = new Date(dateString);
        return date.toLocaleDateString('en-GB', { day: '2-digit', month: '2-digit', year: '2-digit' }).replace(/\//g, '.');
    }

    function formatTimeStr(dateString) {
        const date = new Date(dateString);
        return date.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
    }

    // Render table
    function renderTable(logs) {
        logsBody.innerHTML = '';
        totalRecordsEl.textContent = `${logs.length} records`;
        
        logs.forEach((log, index) => {
            const tr = document.createElement('tr');
            
            const dateStr = formatDateStr(log.timestamp);
            const timeStr = formatTimeStr(log.timestamp);
            
            tr.innerHTML = `
                <td>${index + 1}</td>
                <td><span class="plate-badge">${log.plate_number}</span></td>
                <td>${log.vehicle_type}</td>
                <td>${dateStr}</td>
                <td>${timeStr}</td>
                <td>Main Gate</td>
                <td><button class="img-btn">${log.plate_number}</button></td>
            `;
            logsBody.appendChild(tr);
        });
        
        // Render Database Table
        const dbBody = document.getElementById('db-body');
        if (dbBody) {
            dbBody.innerHTML = '';
            logs.forEach((log, index) => {
                const tr = document.createElement('tr');
                tr.innerHTML = `
                    <td>${index + 1}</td>
                    <td><span class="plate-badge">${log.plate_number}</span></td>
                    <td>${log.vehicle_type}</td>
                    <td>${formatDateStr(log.timestamp)}</td>
                    <td>${formatTimeStr(log.timestamp)}</td>
                    <td>${log.log_type || 'Entry'}</td>
                `;
                dbBody.appendChild(tr);
            });
        }
    }
    
    // Animation for metrics
    function animateValue(obj, start, end, duration) {
        let startTimestamp = null;
        const step = (timestamp) => {
            if (!startTimestamp) startTimestamp = timestamp;
            const progress = Math.min((timestamp - startTimestamp) / duration, 1);
            obj.innerHTML = Math.floor(progress * (end - start) + start);
            if (progress < 1) {
                window.requestAnimationFrame(step);
            }
        };
        window.requestAnimationFrame(step);
    }
    
    function calculateMetrics(logs) {
        const today = new Date().toDateString();
        
        let todayCount = 0;
        let weekCount = 0; // Simplified for now
        
        logs.forEach(log => {
            const logDate = new Date(log.timestamp);
            if (logDate.toDateString() === today) {
                todayCount++;
            }
            weekCount++;
        });
        
        // Only animate if value changed significantly to avoid constant jumping, or just set it
        const newWeekCount = logs.length > 0 ? logs.length + 150 : 0;
        
        if (parseInt(metricTodayEl.textContent) !== todayCount) {
            animateValue(metricTodayEl, parseInt(metricTodayEl.textContent) || 0, todayCount, 1000);
        }
        if (parseInt(metricWeekEl.textContent) !== newWeekCount) {
            animateValue(metricWeekEl, parseInt(metricWeekEl.textContent) || 0, newWeekCount, 1000);
        }
    }

    // Fetch logs
    function fetchLogs() {
        fetch('/api/logs?limit=50')
            .then(response => response.json())
            .then(logs => {
                allLogs = logs;
                renderTable(logs);
                calculateMetrics(logs);
            })
            .catch(err => console.error("Error fetching logs:", err));
    }

    // Export to Excel (CSV)
    exportBtn.addEventListener('click', () => {
        if (allLogs.length === 0) {
            alert("No data to export");
            return;
        }
        
        // Create CSV header
        let csvContent = "S.no,Plate No.,Plate type,Date,TimeStamp,Site\n";
        
        // Add data rows
        allLogs.forEach((log, index) => {
            const dateStr = formatDateStr(log.timestamp);
            const timeStr = formatTimeStr(log.timestamp);
            const row = [
                index + 1,
                log.plate_number,
                log.vehicle_type,
                dateStr,
                timeStr,
                "Main Gate"
            ];
            csvContent += row.join(",") + "\n";
        });
        
        // Create a Blob and trigger download
        const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.setAttribute("href", url);
        link.setAttribute("download", "vehicle_logs_export.csv");
        link.style.visibility = 'hidden';
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
    });

    // Auto-refresh every 3 seconds
    fetchLogs();
    setInterval(fetchLogs, 3000);
    
    // Ensure video feed src is set correctly to force a reload
    const videoFeed = document.getElementById('video-feed');
    if (videoFeed) {
        // Appending a timestamp query parameter forces the browser to bypass cache and reload the stream
        videoFeed.src = "/video_feed?t=" + new Date().getTime();
    }

    // --- Sidebar Navigation Logic ---
    const navItems = document.querySelectorAll('.nav-menu li');
    const views = document.querySelectorAll('.view-section');

    navItems.forEach(item => {
        item.addEventListener('click', () => {
            // Remove active class from all
            navItems.forEach(nav => nav.classList.remove('active'));
            // Add active class to clicked
            item.classList.add('active');
            
            // Hide all views
            views.forEach(view => view.classList.remove('active-view'));
            
            // Show target view
            const targetId = item.getAttribute('data-target');
            if (targetId) {
                const targetView = document.getElementById(targetId);
                if (targetView) targetView.classList.add('active-view');
            }
        });
    });

    // --- Search Plate Logic ---
    const searchInput = document.getElementById('plate-search-input');
    const searchBtn = document.getElementById('plate-search-btn');
    const searchBody = document.getElementById('search-body');

    if (searchBtn && searchInput) {
        searchBtn.addEventListener('click', performSearch);
        searchInput.addEventListener('keypress', (e) => {
            if (e.key === 'Enter') performSearch();
        });
    }

    function performSearch() {
        const query = searchInput.value.trim();
        if (!query) return;
        
        searchBtn.textContent = 'Searching...';
        
        fetch(`/api/logs/search?q=${query}`)
            .then(res => res.json())
            .then(data => {
                searchBody.innerHTML = '';
                searchBtn.textContent = 'Search';
                
                if (data.length === 0) {
                    searchBody.innerHTML = '<tr><td colspan="5" style="text-align:center; padding: 20px;">No results found</td></tr>';
                    return;
                }
                
                data.forEach(log => {
                    const tr = document.createElement('tr');
                    tr.innerHTML = `
                        <td><span class="plate-badge">${log.plate_number}</span></td>
                        <td>${log.vehicle_type}</td>
                        <td>${formatDateStr(log.timestamp)}</td>
                        <td>${formatTimeStr(log.timestamp)}</td>
                        <td>${log.log_type || 'Entry'} Gate</td>
                    `;
                    searchBody.appendChild(tr);
                });
            })
            .catch(err => {
                console.error("Search error:", err);
                searchBtn.textContent = 'Search';
            });
    }
});
