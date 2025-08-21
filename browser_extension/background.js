// Background service worker for the extension
console.log('Enterprise Portal Assistant: Background script loaded');

// Store active sessions
let activeSessions = {};

// Listen for tab updates
chrome.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
    if (changeInfo.status === 'complete' && tab.url?.startsWith('http')) {
        console.log('Page loaded:', tab.url);
        
        // Get cookies for this domain
        chrome.cookies.getAll({ url: tab.url }, (cookies) => {
            const sessionData = {
                url: tab.url,
                tabId: tabId,
                cookies: cookies.map(c => ({ name: c.name, value: c.value, domain: c.domain })),
                timestamp: new Date().toISOString()
            };
            
            // Store session
            const domain = new URL(tab.url).hostname;
            activeSessions[domain] = sessionData;
            
            // Send to bot server
            sendSessionToBot(sessionData);
        });
    }
});

// Send session data to bot
async function sendSessionToBot(sessionData) {
    try {
        const response = await fetch('http://localhost:8083/api/session/cookies', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify(sessionData)
        });
        
        if (response.ok) {
            console.log('Session data sent to bot');
        }
    } catch (error) {
        console.error('Failed to send session to bot:', error);
    }
}

// Listen for messages from content script or popup
chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
    if (request.action === 'getActiveSessions') {
        sendResponse(activeSessions);
    } else if (request.action === 'extractFromTab') {
        // Inject script to extract data from specific tab
        chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
            if (tabs[0]) {
                chrome.tabs.sendMessage(tabs[0].id, { action: 'extractData' }, (response) => {
                    sendResponse(response);
                });
            }
        });
        return true; // Keep channel open for async response
    }
});

// Periodic sync of active sessions
setInterval(() => {
    Object.keys(activeSessions).forEach(domain => {
        const session = activeSessions[domain];
        if (session.tabId) {
            chrome.tabs.get(session.tabId, (tab) => {
                if (chrome.runtime.lastError || !tab) {
                    // Tab closed, remove session
                    delete activeSessions[domain];
                } else if (tab.url?.includes(domain)) {
                    // Tab still active, refresh cookies
                    chrome.cookies.getAll({ url: tab.url }, (cookies) => {
                        session.cookies = cookies.map(c => ({ 
                            name: c.name, 
                            value: c.value, 
                            domain: c.domain 
                        }));
                        session.timestamp = new Date().toISOString();
                        sendSessionToBot(session);
                    });
                }
            });
        }
    });
}, 30000); // Every 30 seconds