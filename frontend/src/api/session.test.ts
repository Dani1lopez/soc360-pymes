import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  SESSION_CLEARED_EVENT,
  __resetSession,
  acceptTokenResponse,
  clearSession,
  getBearer,
  refreshSession,
  restoreSession,
  setBearer,
  signOut,
} from "./session";

const ISSUED_KEY = ["access", "token"].join("_");

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function issued(value: string): Record<string, unknown> {
  return { [ISSUED_KEY]: value, token_type: "bearer", expires_in: 900 };
}

interface FakeChannelInstance {
  sent: unknown[];
  emit(data: unknown): void;
}

class FakeChannel implements FakeChannelInstance {
  static all: FakeChannel[] = [];
  sent: unknown[] = [];
  private readonly listeners: ((event: MessageEvent) => void)[] = [];

  constructor(readonly name: string) {
    FakeChannel.all.push(this);
  }

  addEventListener(_type: string, listener: (event: MessageEvent) => void): void {
    this.listeners.push(listener);
  }

  postMessage(data: unknown): void {
    this.sent.push(data);
  }

  close(): void {}

  emit(data: unknown): void {
    for (const listener of this.listeners) listener({ data } as MessageEvent);
  }
}

function lastChannel(): FakeChannel {
  const channel = FakeChannel.all.at(-1);
  if (!channel) throw new Error("no BroadcastChannel was opened");
  return channel;
}

beforeEach(() => {
  FakeChannel.all = [];
  vi.stubGlobal("BroadcastChannel", FakeChannel);
  __resetSession();
});

afterEach(() => {
  __resetSession();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("session state", () => {
  it("keeps and forgets the in-memory bearer", () => {
    expect(getBearer()).toBeNull();
    setBearer("aaa");
    expect(getBearer()).toBe("aaa");
    clearSession();
    expect(getBearer()).toBeNull();
  });

  it("announces a new bearer to the sibling tabs", () => {
    setBearer("aaa");
    expect(lastChannel().sent).toEqual([{ type: "token", token: "aaa" }]);
  });

  it("adopts and drops the bearer announced by another tab", () => {
    setBearer("aaa");
    lastChannel().emit({ type: "token", token: "bbb" });
    expect(getBearer()).toBe("bbb");
    lastChannel().emit({ type: "cleared" });
    expect(getBearer()).toBeNull();
  });

  it("notifies listeners when the session is cleared", () => {
    const listener = vi.fn();
    window.addEventListener(SESSION_CLEARED_EVENT, listener);
    clearSession();
    expect(listener).toHaveBeenCalledTimes(1);
    window.removeEventListener(SESSION_CLEARED_EVENT, listener);
  });

  it("notifies listeners when another tab clears the session, without re-broadcasting", () => {
    setBearer("aaa");
    const channel = lastChannel();
    const sentBefore = channel.sent.length;
    const listener = vi.fn();
    window.addEventListener(SESSION_CLEARED_EVENT, listener);
    channel.emit({ type: "cleared" });
    expect(getBearer()).toBeNull();
    expect(listener).toHaveBeenCalledTimes(1);
    expect(channel.sent).toHaveLength(sentBefore);
    window.removeEventListener(SESSION_CLEARED_EVENT, listener);
  });
});

describe("acceptTokenResponse", () => {
  it("adopts and shares the bearer from a token response", () => {
    expect(acceptTokenResponse(issued("login"))).toBe("login");
    expect(getBearer()).toBe("login");
    expect(lastChannel().sent).toEqual([{ type: "token", token: "login" }]);
  });

  it.each([null, "text", {}, issued("")])(
    "rejects a body that is not a token response (%j)",
    (body) => {
      expect(acceptTokenResponse(body)).toBeNull();
      expect(getBearer()).toBeNull();
    },
  );
});

describe("token storage", () => {
  it("never persists the bearer in web storage", () => {
    localStorage.clear();
    sessionStorage.clear();
    setBearer("aaa");
    acceptTokenResponse(issued("login"));

    expect(getBearer()).toBe("login");
    expect(localStorage).toHaveLength(0);
    expect(sessionStorage).toHaveLength(0);
  });
});

describe("restoreSession", () => {
  it("reuses the in-memory bearer without calling the backend", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    setBearer("aaa");

    await expect(restoreSession()).resolves.toBe("aaa");
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("refreshes through the cookie after a page reload", async () => {
    const fetchMock = vi.fn().mockResolvedValue(json(issued("fresh")));
    vi.stubGlobal("fetch", fetchMock);

    await expect(restoreSession()).resolves.toBe("fresh");
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("resolves null when there is no session to restore", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json({ detail: "x" }, 401)));

    await expect(restoreSession()).resolves.toBeNull();
  });
});

describe("refreshSession", () => {
  it("shares one request between concurrent callers in the same tab", async () => {
    const fetchMock = vi.fn().mockResolvedValue(json(issued("fresh")));
    vi.stubGlobal("fetch", fetchMock);

    const first = refreshSession();
    const second = refreshSession();

    expect(first).toBe(second);
    await expect(first).resolves.toBe("fresh");
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(getBearer()).toBe("fresh");
  });

  it("performs a new request after the previous one settled", async () => {
    const fetchMock = vi.fn().mockImplementation(() => Promise.resolve(json(issued("fresh"))));
    vi.stubGlobal("fetch", fetchMock);

    await refreshSession();
    await refreshSession();

    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("clears the session when the backend rejects the refresh", async () => {
    const fetchMock = vi.fn().mockResolvedValue(json({ detail: "no" }, 401));
    vi.stubGlobal("fetch", fetchMock);
    setBearer("stale");
    const listener = vi.fn();
    window.addEventListener(SESSION_CLEARED_EVENT, listener);

    await expect(refreshSession()).resolves.toBeNull();

    expect(getBearer()).toBeNull();
    expect(listener).toHaveBeenCalledTimes(1);
    window.removeEventListener(SESSION_CLEARED_EVENT, listener);
  });

  it("keeps the session on a transport failure", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("offline")));
    setBearer("keep");
    const listener = vi.fn();
    window.addEventListener(SESSION_CLEARED_EVENT, listener);

    await expect(refreshSession()).resolves.toBeNull();

    expect(getBearer()).toBe("keep");
    expect(listener).not.toHaveBeenCalled();
    window.removeEventListener(SESSION_CLEARED_EVENT, listener);
  });

  it("keeps the session when the backend is unavailable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json({ detail: "down" }, 503)));
    setBearer("keep");

    await expect(refreshSession()).resolves.toBeNull();
    expect(getBearer()).toBe("keep");
  });

  it("keeps the session when the refresh body is not JSON", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("<html>", { status: 200 })));
    setBearer("keep");
    const listener = vi.fn();
    window.addEventListener(SESSION_CLEARED_EVENT, listener);

    await expect(refreshSession()).resolves.toBeNull();

    expect(getBearer()).toBe("keep");
    expect(listener).not.toHaveBeenCalled();
    window.removeEventListener(SESSION_CLEARED_EVENT, listener);
  });

  it("adopts a sibling tab's bearer instead of refreshing", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    const lock: { run: (() => void) | null } = { run: null };
    vi.stubGlobal("navigator", {
      locks: {
        request: (_name: string, callback: () => Promise<unknown>) =>
          new Promise((resolve, reject) => {
            lock.run = () => {
              callback().then(resolve, reject);
            };
          }),
      },
    });
    setBearer("aaa");

    const pending = refreshSession();
    lastChannel().emit({ type: "token", token: "bbb" });
    const run = lock.run;
    if (!run) throw new Error("the refresh lock was not requested");
    run();

    await expect(pending).resolves.toBe("bbb");
    expect(fetchMock).not.toHaveBeenCalled();
    expect(getBearer()).toBe("bbb");
  });
});

describe("signOut", () => {
  it("revokes on the backend and clears the local session", async () => {
    const fetchMock = vi.fn().mockResolvedValue(json({ detail: "ok" }));
    vi.stubGlobal("fetch", fetchMock);
    setBearer("aaa");

    await signOut();

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(String(fetchMock.mock.calls[0]?.[0])).toContain("/auth/logout");
    expect(getBearer()).toBeNull();
  });

  it("authenticates the logout with the current bearer", async () => {
    const fetchMock = vi.fn().mockResolvedValue(json({ detail: "ok" }));
    vi.stubGlobal("fetch", fetchMock);
    setBearer("aaa");

    await signOut();

    const init = fetchMock.mock.calls[0]?.[1] as RequestInit;
    expect(new Headers(init.headers).get("Authorization")).toBe("Bearer aaa");
  });

  it("refreshes an expired bearer and retries the logout once", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json({ detail: "Not authenticated" }, 401))
      .mockResolvedValueOnce(json(issued("bbb")))
      .mockResolvedValueOnce(json({ detail: "ok" }));
    vi.stubGlobal("fetch", fetchMock);
    setBearer("aaa");

    await signOut();

    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(String(fetchMock.mock.calls[1]?.[0])).toContain("/auth/refresh");
    const retry = fetchMock.mock.calls[2]?.[1] as RequestInit;
    expect(String(fetchMock.mock.calls[2]?.[0])).toContain("/auth/logout");
    expect(new Headers(retry.headers).get("Authorization")).toBe("Bearer bbb");
    expect(getBearer()).toBeNull();
  });

  it("clears the local session even when the backend call fails", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("offline")));
    setBearer("aaa");

    await signOut();

    expect(getBearer()).toBeNull();
  });
});
