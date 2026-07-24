const fs = require('fs');
const html = fs.readFileSync('dashboard_vps_backup.html', 'utf8');
const scriptMatch = html.match(/<script>([\s\S]*)<\/script>/);
if (scriptMatch) {
    const js = scriptMatch[1];
    try {
        require('vm').createScript(js, {filename: 'dashboard.js'});
        console.log('NO ERRORS');
    } catch(e) {
        console.log('Error:', e.message);
        // Find approximate line
        const lines = js.split('\n');
        const lineMatch = e.stack.match(/:(\d+)/);
        if (lineMatch) {
            const ln = parseInt(lineMatch[1]);
            console.log('At JS line:', ln);
            console.log('Context:');
            for (let i = Math.max(0, ln-3); i < Math.min(lines.length, ln+2); i++) {
                console.log(`  ${i+1}: ${lines[i].substring(0,150)}`);
            }
        }
    }
}
