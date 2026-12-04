export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...options?.headers,
    },
  });
  if (!response.ok) {
    const text = await response.text();
    try {
      const parsed = JSON.parse(text) as { detail?: string };
      throw new Error(parsed.detail || text || `Request failed (${response.status})`);
    } catch (err) {
      if (err instanceof SyntaxError) {
        throw new Error(text || `Request failed (${response.status})`);
      }
      throw err;
    }
  }
  return response.json() as Promise<T>;
}
