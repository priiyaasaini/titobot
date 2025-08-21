// Universal Content Script - Works on ANY website
console.log('Universal Portal Assistant: Active on', window.location.hostname);

// Smart data extraction that works on any portal
function extractUniversalData() {
    const data = {
        timestamp: new Date().toISOString(),
        url: window.location.href,
        domain: window.location.hostname,
        pageTitle: document.title,
        detectedData: {},
        extractedNumbers: {},
        extractedTables: [],
        allText: []
    };

    // Keywords to look for in any portal
    const keywords = {
        leave: ['sick', 'vacation', 'leave', 'pto', 'time off', 'absence', 'holiday', 'personal'],
        balance: ['balance', 'available', 'remaining', 'eligibility', 'usage', 'total'],
        points: ['points', 'rewards', 'credits', 'gift', 'redeem'],
        employee: ['employee', 'name', 'id', 'department', 'manager', 'position'],
        dates: ['from', 'until', 'between', 'start', 'end', 'date']
    };

    // 1. Extract all text with numbers (most important data usually has numbers)
    const allElements = document.querySelectorAll('*');
    allElements.forEach(elem => {
        // Skip script and style elements
        if (elem.tagName === 'SCRIPT' || elem.tagName === 'STYLE') return;
        
        // Get direct text content (not from children)
        const text = Array.from(elem.childNodes)
            .filter(node => node.nodeType === Node.TEXT_NODE)
            .map(node => node.textContent.trim())
            .join(' ')
            .trim();
        
        if (text && text.length > 2 && text.length < 500) {
            // Check if text contains numbers
            const hasNumber = /\d/.test(text);
            
            // Check if text contains any keywords
            let matchedKeywords = [];
            Object.entries(keywords).forEach(([category, words]) => {
                words.forEach(word => {
                    if (text.toLowerCase().includes(word)) {
                        matchedKeywords.push(`${category}:${word}`);
                    }
                });
            });
            
            if (hasNumber || matchedKeywords.length > 0) {
                // Extract numbers with context
                const numberMatches = text.match(/(\d+(?:\.\d+)?)\s*([a-zA-Z]+)?/g);
                if (numberMatches) {
                    numberMatches.forEach(match => {
                        const [, number, unit] = match.match(/(\d+(?:\.\d+)?)\s*([a-zA-Z]+)?/) || [];
                        if (number) {
                            // Store with context
                            const key = text.substring(0, 50).replace(/[^a-zA-Z0-9]/g, '_');
                            data.extractedNumbers[key] = {
                                value: parseFloat(number),
                                unit: unit || '',
                                context: text,
                                keywords: matchedKeywords
                            };
                        }
                    });
                }
                
                // Store full text if it has keywords
                if (matchedKeywords.length > 0) {
                    data.allText.push({
                        text: text,
                        keywords: matchedKeywords,
                        hasNumber: hasNumber,
                        element: elem.tagName,
                        class: elem.className
                    });
                }
            }
        }
    });

    // 2. Extract all tables (often contain structured data)
    const tables = document.querySelectorAll('table');
    tables.forEach((table, index) => {
        const tableData = {
            headers: [],
            rows: [],
            detectedType: null
        };
        
        // Get headers
        const headers = table.querySelectorAll('th');
        headers.forEach(th => {
            tableData.headers.push(th.textContent.trim());
        });
        
        // Get rows
        const rows = table.querySelectorAll('tbody tr');
        rows.forEach(row => {
            const rowData = {};
            const cells = row.querySelectorAll('td');
            cells.forEach((cell, i) => {
                const header = tableData.headers[i] || `col_${i}`;
                rowData[header] = cell.textContent.trim();
            });
            if (Object.keys(rowData).length > 0) {
                tableData.rows.push(rowData);
            }
        });
        
        // Detect table type based on content
        const tableText = table.textContent.toLowerCase();
        if (tableText.includes('sick') || tableText.includes('leave') || tableText.includes('vacation')) {
            tableData.detectedType = 'leave_balance';
        } else if (tableText.includes('point') || tableText.includes('reward')) {
            tableData.detectedType = 'rewards';
        }
        
        if (tableData.rows.length > 0 || tableData.headers.length > 0) {
            data.extractedTables.push(tableData);
        }
    });

    // 3. Smart detection for specific portals
    const hostname = window.location.hostname;
    
    // Amdocs MIS Portal
    if (hostname.includes('amdocs.com')) {
        // Look for sick leave balance specifically
        const sickBalance = Array.from(document.querySelectorAll('*')).find(el => 
            el.textContent.includes('SICKNESS BALANCE')
        );
        if (sickBalance) {
            const parent = sickBalance.parentElement || sickBalance;
            const text = parent.textContent;
            const numbers = text.match(/\d+/g);
            if (numbers) {
                data.detectedData.sickBalance = numbers[0];
                data.detectedData.sickAnnualEligibility = numbers[1];
                data.detectedData.sickUsage = numbers[2];
            }
        }
    }
    
    // Vantage Circle
    if (hostname.includes('vantagecircle.com')) {
        data.detectedData.portal = 'vantage_circle';
        // Points are usually in elements with 'point' in class
        document.querySelectorAll('[class*="point"]').forEach(elem => {
            const text = elem.textContent;
            const points = text.match(/\d+/);
            if (points) {
                data.detectedData.giftPoints = points[0];
            }
        });
    }
    
    // ServiceNow
    if (hostname.includes('service-now.com')) {
        data.detectedData.portal = 'servicenow';
    }

    // 4. Extract from page's JavaScript variables (if exposed)
    try {
        // Common variable names used in portals
        const jsVars = ['userData', 'userInfo', 'employeeData', 'leaveBalance', 'points'];
        jsVars.forEach(varName => {
            if (window[varName] !== undefined) {
                data.detectedData[`js_${varName}`] = window[varName];
            }
        });
    } catch (e) {
        // Continue
    }

    // 5. Extract from localStorage
    try {
        const storageData = {};
        for (let i = 0; i < localStorage.length; i++) {
            const key = localStorage.key(i);
            // Only get relevant keys
            if (key.toLowerCase().includes('user') || 
                key.toLowerCase().includes('balance') ||
                key.toLowerCase().includes('leave') ||
                key.toLowerCase().includes('point')) {
                try {
                    storageData[key] = JSON.parse(localStorage.getItem(key));
                } catch {
                    storageData[key] = localStorage.getItem(key);
                }
            }
        }
        if (Object.keys(storageData).length > 0) {
            data.detectedData.localStorage = storageData;
        }
    } catch (e) {
        // Continue
    }

    console.log('Extracted universal data:', data);
    return data;
}

// Send data to bot
async function sendDataToBot(data) {
    try {
        const response = await fetch('http://localhost:8083/api/session/universal', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify(data)
        });
        
        if (response.ok) {
            console.log('Data sent successfully to bot');
        }
    } catch (error) {
        console.error('Failed to send data to bot:', error);
    }
}

// Extract data after page loads
setTimeout(() => {
    const data = extractUniversalData();
    
    // Store in Chrome storage
    chrome.storage.local.set({ 
        [`data_${window.location.hostname}`]: data,
        lastUpdate: new Date().toISOString()
    });
    
    // Send to bot
    sendDataToBot(data);
}, 3000);

// Re-extract when page changes (for SPAs)
let lastUrl = window.location.href;
const urlObserver = new MutationObserver(() => {
    if (window.location.href !== lastUrl) {
        lastUrl = window.location.href;
        setTimeout(() => {
            const data = extractUniversalData();
            sendDataToBot(data);
        }, 2000);
    }
});

urlObserver.observe(document.body, {
    childList: true,
    subtree: true
});

// Listen for manual extraction requests
chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
    if (request.action === 'extractData') {
        const data = extractUniversalData();
        sendResponse(data);
    }
    return true;
});