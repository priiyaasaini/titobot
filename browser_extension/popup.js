// Popup script for the extension
document.addEventListener('DOMContentLoaded', () => {
    checkConnection();
    loadSessions();
    loadExtractedData();
    
    // Extract button
    document.getElementById('extractBtn').addEventListener('click', extractData);
    
    // Open chat button
    document.getElementById('openChatBtn').addEventListener('click', () => {
        chrome.tabs.create({ url: 'http://localhost:8083/session-chat.html' });
    });
    
    // Sync button
    document.getElementById('syncBtn').addEventListener('click', syncSessions);
});

async function checkConnection() {
    try {
        const response = await fetch('http://localhost:8083/api/session/status');
        const statusDiv = document.getElementById('status');
        
        if (response.ok) {
            statusDiv.className = 'status connected';
            statusDiv.textContent = '✓ Connected to bot server';
        } else {
            statusDiv.className = 'status disconnected';
            statusDiv.textContent = '✗ Bot server not running';
        }
    } catch (error) {
        const statusDiv = document.getElementById('status');
        statusDiv.className = 'status disconnected';
        statusDiv.textContent = '✗ Cannot connect to bot server';
    }
}

function loadSessions() {
    chrome.runtime.sendMessage({ action: 'getActiveSessions' }, (sessions) => {
        const sessionsDiv = document.getElementById('sessions');
        
        if (!sessions || Object.keys(sessions).length === 0) {
            sessionsDiv.innerHTML = '<div class="no-data">No active sessions</div>';
            return;
        }
        
        let html = '';
        Object.keys(sessions).forEach(domain => {
            const session = sessions[domain];
            html += `
                <div class="data-item">
                    <span class="label">Domain:</span> 
                    <span class="value">${domain}</span><br>
                    <span class="label">Cookies:</span> 
                    <span class="value">${session.cookies.length}</span><br>
                    <span class="label">Updated:</span> 
                    <span class="value">${new Date(session.timestamp).toLocaleTimeString()}</span>
                </div>
            `;
        });
        
        sessionsDiv.innerHTML = html;
    });
}

function loadExtractedData() {
    chrome.storage.local.get(['latestEmployeeData'], (result) => {
        const dataDiv = document.getElementById('extractedData');
        
        if (!result.latestEmployeeData) {
            dataDiv.innerHTML = '<div class="no-data">No data extracted yet</div>';
            return;
        }
        
        const data = result.latestEmployeeData;
        let html = '';
        
        if (data.employeeInfo.name) {
            html += `
                <div class="data-item">
                    <span class="label">Employee:</span> 
                    <span class="value">${data.employeeInfo.name}</span>
                </div>
            `;
        }
        
        if (Object.keys(data.timeOffData).length > 0) {
            html += '<div class="data-item"><span class="label">Time Off Balances:</span><br>';
            Object.entries(data.timeOffData).forEach(([type, value]) => {
                html += `${type}: ${value} days<br>`;
            });
            html += '</div>';
        }
        
        if (data.extractedText.length > 0) {
            html += `
                <div class="data-item">
                    <span class="label">Extracted Items:</span> 
                    <span class="value">${data.extractedText.length}</span>
                </div>
            `;
        }
        
        html += `
            <div class="data-item">
                <span class="label">Page:</span> 
                <span class="value">${data.pageTitle}</span><br>
                <span class="label">Time:</span> 
                <span class="value">${new Date(data.timestamp).toLocaleString()}</span>
            </div>
        `;
        
        dataDiv.innerHTML = html || '<div class="no-data">No relevant data found</div>';
    });
}

async function extractData() {
    const btn = document.getElementById('extractBtn');
    btn.disabled = true;
    btn.textContent = 'Extracting...';
    
    try {
        // Get current tab
        const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
        
        // Work on any website
        console.log('Extracting from:', tab.url);
        
        // Send message to content script
        chrome.tabs.sendMessage(tab.id, { action: 'extractData' }, (response) => {
            if (response) {
                // Store the data
                chrome.storage.local.set({ 
                    latestEmployeeData: response,
                    lastUpdate: new Date().toISOString()
                });
                
                // Send to bot server
                fetch('http://localhost:8083/api/session/data', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(response)
                });
                
                // Reload display
                loadExtractedData();
                
                btn.textContent = 'Data Extracted!';
                setTimeout(() => {
                    btn.textContent = 'Extract Current Page Data';
                }, 2000);
            }
        });
    } catch (error) {
        console.error('Extraction error:', error);
        btn.textContent = 'Extraction Failed';
        setTimeout(() => {
            btn.textContent = 'Extract Current Page Data';
        }, 2000);
    } finally {
        btn.disabled = false;
    }
}

async function syncSessions() {
    const btn = document.getElementById('syncBtn');
    btn.disabled = true;
    btn.textContent = 'Syncing...';
    
    try {
        chrome.runtime.sendMessage({ action: 'getActiveSessions' }, async (sessions) => {
            if (sessions) {
                await fetch('http://localhost:8083/api/session/sync', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(sessions)
                });
                
                btn.textContent = 'Synced!';
                loadSessions();
            }
        });
    } catch (error) {
        console.error('Sync error:', error);
        btn.textContent = 'Sync Failed';
    } finally {
        setTimeout(() => {
            btn.disabled = false;
            btn.textContent = 'Sync All Sessions';
        }, 2000);
    }
}