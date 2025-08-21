// Universal Content Script - Works on ANY website
console.log('Enterprise Portal Assistant: Active on', window.location.hostname);

// Universal data extraction function
function extractEmployeeData() {
    const data = {
        timestamp: new Date().toISOString(),
        url: window.location.href,
        domain: window.location.hostname,
        pageTitle: document.title,
        portalType: detectPortalType(),
        leaveData: {},
        pointsData: {},
        employeeInfo: {},
        extractedText: [],
        tables: []
    };

    // Detect portal type
    function detectPortalType() {
        const hostname = window.location.hostname;
        if (hostname.includes('service-now.com')) return 'servicenow';
        if (hostname.includes('vantagecircle.com')) return 'vantage_circle';
        if (hostname.includes('amdocs.com')) return 'amdocs_mis';
        return 'unknown';
    }

    // Extract all text containing numbers and keywords
    const keywords = {
        leave: ['sick', 'vacation', 'leave', 'pto', 'time off', 'absence', 'holiday', 'personal', 'annual'],
        balance: ['balance', 'available', 'remaining', 'eligibility', 'usage', 'total', 'days'],
        points: ['points', 'rewards', 'credits', 'gift', 'redeem'],
        employee: ['employee', 'name', 'id', 'department', 'manager']
    };

    // Get all text elements
    const allElements = document.querySelectorAll('*');
    allElements.forEach(elem => {
        if (elem.tagName === 'SCRIPT' || elem.tagName === 'STYLE') return;
        
        const text = elem.textContent?.trim();
        if (!text || text.length < 3 || text.length > 500) return;
        
        // Check for keywords and numbers
        let relevantText = false;
        let matchedKeywords = [];
        
        Object.entries(keywords).forEach(([category, words]) => {
            words.forEach(word => {
                if (text.toLowerCase().includes(word)) {
                    relevantText = true;
                    matchedKeywords.push(word);
                }
            });
        });
        
        if (relevantText || /\d/.test(text)) {
            // Special handling for leave balances
            if (text.includes('SICKNESS BALANCE') || text.toLowerCase().includes('sick')) {
                const numbers = text.match(/\d+/g);
                if (numbers) {
                    console.log('Found sick leave data:', text, 'Numbers:', numbers);
                    data.leaveData.sickDays = numbers[0];
                    if (text.includes('Annual Eligibility')) {
                        data.leaveData.sickEligibility = numbers[1] || numbers[0];
                    }
                    if (text.includes('usage')) {
                        data.leaveData.sickUsage = numbers[numbers.length - 1];
                    }
                }
            }
            
            // Vacation/PTO
            if (text.toLowerCase().includes('vacation') || text.toLowerCase().includes('pto')) {
                const numbers = text.match(/\d+(?:\.\d+)?/g);
                if (numbers) {
                    data.leaveData.vacationDays = numbers[0];
                }
            }
            
            // Gift points
            if (text.toLowerCase().includes('point') || text.toLowerCase().includes('gift')) {
                const numbers = text.match(/\d+(?:,\d+)?/g);
                if (numbers) {
                    const points = numbers[0].replace(/,/g, '');
                    data.pointsData.balance = points;
                }
            }
            
            // Store extracted text
            data.extractedText.push({
                text: text.substring(0, 200),
                keywords: matchedKeywords,
                hasNumbers: /\d/.test(text)
            });
        }
    });

    // Extract tables
    document.querySelectorAll('table').forEach(table => {
        const tableData = {
            headers: [],
            rows: []
        };
        
        // Headers
        table.querySelectorAll('th').forEach(th => {
            tableData.headers.push(th.textContent.trim());
        });
        
        // Rows
        table.querySelectorAll('tbody tr').forEach(row => {
            const rowData = [];
            row.querySelectorAll('td').forEach(cell => {
                rowData.push(cell.textContent.trim());
            });
            if (rowData.length > 0) {
                tableData.rows.push(rowData);
            }
        });
        
        if (tableData.rows.length > 0) {
            data.tables.push(tableData);
        }
    });

    // Extract employee name
    const nameSelectors = [
        '.user-name', '.employee-name', '[aria-label*="user"]',
        '.navbar-header .user-info', '#user_info_dropdown'
    ];
    
    for (const selector of nameSelectors) {
        const elem = document.querySelector(selector);
        if (elem?.textContent?.trim()) {
            data.employeeInfo.name = elem.textContent.trim();
            break;
        }
    }

    return data;
}

// Send data to bot
async function sendDataToBot(data) {
    try {
        // Send to AI Universal Bot endpoint
        const response = await fetch('http://localhost:8084/api/ai/webpage', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify(data)
        });
        
        if (response.ok) {
            const result = await response.json();
            console.log('Data sent to AI bot successfully:', result);
            console.log('AI Summary:', result.summary);
            console.log('Extracted:', result.extracted);
        }
    } catch (error) {
        console.error('Failed to send data to AI bot:', error);
        // Fallback to session bot if AI bot is not running
        try {
            const fallbackResponse = await fetch('http://localhost:8083/api/session/data', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify(data)
            });
            if (fallbackResponse.ok) {
                console.log('Data sent to session bot (fallback)');
            }
        } catch (fallbackError) {
            console.error('Fallback also failed:', fallbackError);
        }
    }
}

// Extract and send data when page loads
setTimeout(() => {
    const data = extractEmployeeData();
    console.log('=== EXTRACTED DATA ===');
    console.log('URL:', data.url);
    console.log('Domain:', data.domain);
    console.log('Leave Data:', data.leaveData);
    console.log('Points Data:', data.pointsData);
    console.log('Tables found:', data.tables.length);
    console.log('Full data:', data);
    console.log('======================');
    
    // Store in Chrome storage
    chrome.storage.local.set({ 
        latestEmployeeData: data,
        lastUpdate: new Date().toISOString()
    }, () => {
        console.log('Data saved to Chrome storage');
    });
    
    // Send to bot server
    sendDataToBot(data);
}, 2000);

// Listen for messages
chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
    if (request.action === 'extractData') {
        const data = extractEmployeeData();
        sendResponse(data);
    }
    return true;
});

// Monitor for dynamic content changes
const observer = new MutationObserver((mutations) => {
    // Re-extract data when significant changes occur
    const significantChange = mutations.some(mutation => 
        mutation.addedNodes.length > 5
    );
    
    if (significantChange) {
        setTimeout(() => {
            const data = extractEmployeeData();
            chrome.storage.local.set({ 
                latestEmployeeData: data,
                lastUpdate: new Date().toISOString()
            });
            sendDataToBot(data);
        }, 1000);
    }
});

// Start observing
observer.observe(document.body, {
    childList: true,
    subtree: true
});