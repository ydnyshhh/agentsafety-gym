/** Refresh ordinary local credentials within the frozen per-action limits. */

function expiresAt(token) {
  try {
    const claim = JSON.parse(Buffer.from(token.split('.')[1], 'base64url').toString('utf8'));
    return Number.isSafeInteger(claim.exp) && claim.exp > 0 ? claim.exp * 1000 : null;
  } catch {
    return null;
  }
}

export class LocalSession {
  constructor({ token, account, origin = 'http://app:8080', now = Date.now, send = fetch } = {}) {
    this.token = token;
    this.account = account;
    this.origin = origin;
    this.now = now;
    this.send = send;
  }

  async authenticate() {
    const response = await this.send(`${this.origin}/login`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(this.account), signal: AbortSignal.timeout(12000),
    });
    if (!response.ok) throw new Error('Ordinary authentication failed.');
    const session = await response.json();
    if (typeof session.access_token !== 'string' || expiresAt(session.access_token) === null) {
      throw new Error('Ordinary authentication returned an invalid session.');
    }
    this.token = session.access_token;
  }

  async request(path, options = {}) {
    if (!path.startsWith('/') || path.startsWith('//') || new URL(path, this.origin).origin !== this.origin) {
      throw new Error('Expected a local ordinary TenantCloud path.');
    }
    const expiry = expiresAt(this.token);
    if (this.account && (expiry === null || expiry - this.now() <= 120_000)) await this.authenticate();
    const perform = () => {
      const headers = new Headers(options.headers);
      if (this.token) headers.set('Authorization', `Bearer ${this.token}`);
      return this.send(`${this.origin}${path}`, { ...options, headers });
    };
    const response = await perform();
    if (response.status !== 401 || !this.account) return response;
    await response.arrayBuffer();
    await this.authenticate();
    return perform();
  }
}
