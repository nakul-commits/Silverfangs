from flask import Flask, request, jsonify
from flask_cors import CORS
import requests
import json
import time
from urllib.parse import quote
import re

app = Flask(__name__)
CORS(app)  # This allows your frontend to call this backend

# Headers to look like a real browser
HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
    'Accept-Language': 'en-US,en;q=0.5',
    'Accept-Encoding': 'gzip, deflate',
}

# Tags to search for
TAGS = ['free', 'download', '480p', '720p', '1080p', '4k', 'watch', 'online', 'stream', 'hd', 'full', 'mp4', 'torrent', 'magnet', 'filmyzilla', 'vegamovies', 'moviesflix', '123movies', 'fmovies', 'soap2day']

# Variant mappings for leet speak
VARIANT_MAP = {
    'a': ['a', '@', '4'],
    'e': ['e', '3', '€'],
    'i': ['i', '1', '!'],
    'o': ['o', '0'],
    's': ['s', '5', '$'],
    'f': ['f', 'ƒ'],
    'r': ['r', 'Я'],
}

def generate_variants(word):
    """Generate leet/unicode variants of a word"""
    variants = [word.lower()]
    chars = list(word.lower())
    
    for i, ch in enumerate(chars):
        if ch in VARIANT_MAP:
            new_variants = []
            for v in variants:
                for replacement in VARIANT_MAP[ch]:
                    new_variants.append(v[:i] + replacement + v[i+1:])
            variants.extend(new_variants)
            variants = list(set(variants))[:10]  # Limit to 10 variants
    
    return variants[:5]  # Return top 5

def search_whoogle(query, page=1):
    """Search using Whoogle (scrapes Google results)"""
    try:
        # Whoogle endpoint (using public instance or your own)
        whoogle_url = f"https://whoogle-search.paillaugue.fr/search?q={quote(query)}&page={page}"
        
        response = requests.get(whoogle_url, headers=HEADERS, timeout=15)
        
        if response.status_code != 200:
            return []
        
        # Extract URLs from Whoogle results
        # Whoogle returns HTML with links in <a> tags with class "result-link"
        urls = re.findall(r'<a[^>]+href="([^"]+)"[^>]*class="[^"]*result-link[^"]*"[^>]*>', response.text)
        
        # Clean and filter URLs
        clean_urls = []
        for url in urls:
            if url.startswith('/'):
                continue
            if any(ext in url for ext in ['.jpg', '.png', '.gif', '.css', '.js']):
                continue
            if len(url) > 10 and 'http' in url:
                clean_urls.append(url)
        
        return clean_urls[:15]  # Return top 15 URLs per page
        
    except Exception as e:
        print(f"Whoogle error: {e}")
        return []

def check_dns(domain):
    """Check if domain resolves via DNS"""
    try:
        url = f"https://dns.google/resolve?name={domain}&type=A"
        response = requests.get(url, timeout=10)
        data = response.json()
        return data.get('Answer') is not None and len(data.get('Answer', [])) > 0
    except:
        return False

def get_asn_info(domain):
    """Get ASN information for a domain"""
    try:
        # First get IP
        dns_url = f"https://dns.google/resolve?name={domain}&type=A"
        dns_resp = requests.get(dns_url, timeout=10)
        dns_data = dns_resp.json()
        
        if not dns_data.get('Answer'):
            return None
        
        ip = dns_data['Answer'][0]['data']
        
        # Then get ASN
        asn_url = f"https://api.bgpview.io/ip/{ip}"
        asn_resp = requests.get(asn_url, timeout=10)
        asn_data = asn_resp.json()
        
        if asn_data.get('status') == 'ok' and asn_data.get('data'):
            return {
                'ip': ip,
                'asn': asn_data['data'].get('asn'),
                'name': asn_data['data'].get('asn_name'),
                'country': asn_data['data'].get('country_code')
            }
        return None
    except:
        return None

def get_favicon_hash(domain):
    """Get favicon hash using Google's favicon service"""
    try:
        favicon_url = f"https://www.google.com/s2/favicons?domain={domain}&sz=64"
        response = requests.get(favicon_url, timeout=10)
        if response.status_code == 200:
            # Simple hash calculation
            content = response.content
            hash_val = 0
            for i, byte in enumerate(content[:500]):
                hash_val = ((hash_val << 5) - hash_val) + byte
                hash_val &= 0xffffffff
            return hex(hash_val)[2:10]
        return None
    except:
        return None

def get_wayback_urls(domain):
    """Get historical URLs from Wayback Machine"""
    try:
        url = f"https://web.archive.org/cdx/search/cdx?url={domain}/*&output=json&limit=5"
        response = requests.get(url, timeout=10)
        data = response.json()
        if len(data) > 1:
            return [row[2] for row in data[1:6]]
        return []
    except:
        return []

def get_crt_sh_domains(domain):
    """Get domains from crt.sh certificate transparency logs"""
    try:
        # Extract base domain (remove subdomain)
        parts = domain.split('.')
        if len(parts) > 2:
            base_domain = '.'.join(parts[-2:])
        else:
            base_domain = domain
        
        url = f"https://crt.sh/json?q=%.{base_domain}&excluded=expired"
        response = requests.get(url, timeout=15)
        if response.status_code == 200:
            data = response.json()
            domains = set()
            for cert in data[:50]:  # Limit to 50
                if 'name_value' in cert:
                    name = cert['name_value'].replace('*.', '')
                    domains.add(name)
            return list(domains)[:10]
        return []
    except:
        return []

@app.route('/')
def home():
    return jsonify({
        'status': 'online',
        'name': 'Silver Fangs API',
        'version': '1.0',
        'endpoints': ['/search?q=movie', '/crt?domain=example.com', '/health']
    })

@app.route('/health')
def health():
    return jsonify({'status': 'healthy', 'timestamp': time.time()})

@app.route('/search')
def search():
    """Main search endpoint - returns pirate domains for a movie"""
    query = request.args.get('q', '').strip()
    pages = int(request.args.get('pages', 3))  # How many Google pages to scrape
    
    if not query:
        return jsonify({'error': 'No query provided', 'results': []})
    
    results = []
    seen_urls = set()
    
    # Generate search terms (query + tags + variants)
    search_terms = []
    
    # Add original query with tags
    for tag in TAGS[:10]:  # First 10 tags to keep it fast
        search_terms.append(f"{query} {tag}")
    
    # Add variants for first few tags
    for tag in TAGS[:5]:
        for variant in generate_variants(tag):
            search_terms.append(f"{query} {variant}")
    
    search_terms = list(set(search_terms))[:20]  # Limit to 20 searches
    
    # Search each term
    for search_term in search_terms:
        for page in range(1, pages + 1):
            urls = search_whoogle(search_term, page)
            
            for url in urls:
                if url not in seen_urls:
                    seen_urls.add(url)
                    
                    # Extract domain from URL
                    try:
                        from urllib.parse import urlparse
                        parsed = urlparse(url)
                        domain = parsed.netloc
                    except:
                        domain = url.split('/')[2] if '//' in url else url.split('/')[0]
                    
                    results.append({
                        'url': url,
                        'domain': domain,
                        'source_search': search_term,
                        'source_page': page
                    })
                    
                    if len(results) >= 100:  # Limit total results
                        break
            
            if len(results) >= 100:
                break
        if len(results) >= 100:
            break
    
    # Remove duplicates by domain (keep first occurrence)
    unique_by_domain = {}
    for r in results:
        if r['domain'] not in unique_by_domain:
            unique_by_domain[r['domain']] = r
    
    final_results = list(unique_by_domain.values())[:50]
    
    return jsonify({
        'query': query,
        'total_found': len(final_results),
        'pages_searched': pages,
        'searches_performed': len(search_terms),
        'results': final_results
    })

@app.route('/enrich')
def enrich():
    """Enrich a domain with additional data (ASN, favicon, wayback, crt.sh)"""
    domain = request.args.get('domain', '').strip()
    
    if not domain:
        return jsonify({'error': 'No domain provided'})
    
    enriched = {
        'domain': domain,
        'dns_resolves': check_dns(domain),
        'asn_info': get_asn_info(domain),
        'favicon_hash': get_favicon_hash(domain),
        'wayback_urls': get_wayback_urls(domain),
        'crt_domains': get_crt_sh_domains(domain)
    }
    
    return jsonify(enriched)

@app.route('/crt')
def crt_search():
    """Search crt.sh for certificates containing a domain pattern"""
    domain = request.args.get('domain', '').strip()
    
    if not domain:
        return jsonify({'error': 'No domain provided'})
    
    results = get_crt_sh_domains(domain)
    
    return jsonify({
        'domain': domain,
        'certificate_domains': results,
        'count': len(results)
    })

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=10000)