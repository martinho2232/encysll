const fs = require('fs');
const html = fs.readFileSync('dashboard_vps_backup.html', 'utf8');
const scriptMatch = html.match(/<script>([\s\S]*)<\/script>/);
if (scriptMatch) {
    const js = scriptMatch[1];
    const lines = js.split('\n');
    // Try parsing incrementally to find the error line
    for (let i = 50; i <= lines.length; i += 50) {
        try {
            new Function(lines.slice(0, i).join('\n'));
        } catch(e) {
            if (i === 50 || true) {
                // Found range, narrow down
                for (let j = Math.max(0, i-50); j <= i; j++) {
                    try {
                        new Function(lines.slice(0, j).join('\n'));
                    } catch(e2) {
                        if (j === Math.max(0, i-50) + 1 || e2.message !== e.message) continue;
                        console.log(`Error near JS line ${j}: ${e2.message}`);
                        console.log(`Content: "${lines[j-1].substring(0,120)}"`);
                        break;
                    }
                }
                break;
            }
        }
    }
}
