import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  PUSH_CHANGE_EVENT,
  currentSubscription,
  detectPushSupport,
  enablePush,
  pushFlagOn,
  setPushFlag,
  subscriptionKeyDiffers,
  urlBase64ToUint8Array,
  type PushEnv,
} from "./push";

const { apiPost } = vi.hoisted(() => ({ apiPost: vi.fn() }));
vi.mock("@/lib/api-client", () => ({ api: { post: apiPost } }));

const base: PushEnv = {
  hasServiceWorker: true,
  hasPushManager: true,
  hasNotification: true,
  userAgent: "Mozilla/5.0 (Linux; Android 14) Chrome/130",
  maxTouchPoints: 5,
  standalone: false,
};

const SAFARI_TAB = {
  ...base,
  hasPushManager: false,
  hasNotification: false,
  userAgent: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Safari/604.1",
};

describe("detectPushSupport", () => {
  it("Android / desktop browser with push APIs", () => {
    expect(detectPushSupport(base)).toBe("supported");
  });
  it("iPhone in a Safari tab → must add to home screen first", () => {
    expect(detectPushSupport(SAFARI_TAB)).toBe("ios-needs-install");
  });
  it("iPad reporting itself as a Mac with touch", () => {
    expect(
      detectPushSupport({ ...SAFARI_TAB, userAgent: "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)" }),
    ).toBe("ios-needs-install");
  });
  it("iPhone home-screen app exposes push → supported", () => {
    expect(detectPushSupport({ ...base, userAgent: SAFARI_TAB.userAgent, standalone: true })).toBe("supported");
  });
  it("old iPhone app without push APIs → unsupported, not an install hint", () => {
    expect(detectPushSupport({ ...SAFARI_TAB, standalone: true })).toBe("unsupported");
  });
});

describe("urlBase64ToUint8Array", () => {
  it("decodes URL-safe base64 without padding", () => {
    expect(Array.from(urlBase64ToUint8Array("AP-_"))).toEqual([0x00, 0xff, 0xbf]);
  });
});

// BUG-48: первая «Включить» падала (подписка до активации service worker),
// подписка со старым ключом сервера переиспользовалась, а признак «push
// включён» не долетал до этой же вкладки.
describe("enablePush и регистрация service worker", () => {
  const KEY = "AP-_";
  const order: string[] = [];
  let existing: {
    endpoint: string;
    options?: { applicationServerKey: ArrayBuffer | null };
    unsubscribe: ReturnType<typeof vi.fn>;
    toJSON: () => unknown;
  } | null;
  const fresh = {
    endpoint: "https://fcm.googleapis.com/fcm/send/fresh",
    toJSON: () => ({ endpoint: "https://fcm.googleapis.com/fcm/send/fresh", keys: { p256dh: "p", auth: "a" } }),
  };
  let resolveReady: (r: unknown) => void;
  let register: ReturnType<typeof vi.fn>;
  let getRegistration: ReturnType<typeof vi.fn>;
  let subscribe: ReturnType<typeof vi.fn>;

  function bytes(...b: number[]) {
    return new Uint8Array(b).buffer;
  }

  beforeEach(() => {
    order.length = 0;
    existing = null;
    apiPost.mockReset();
    apiPost.mockResolvedValue(undefined);
    subscribe = vi.fn(async () => {
      order.push("subscribe");
      return fresh;
    });
    const reg = {
      pushManager: { getSubscription: async () => existing, subscribe },
    };
    register = vi.fn(async () => {
      order.push("register");
      return reg;
    });
    getRegistration = vi.fn(async () => reg);
    const ready = new Promise((r) => {
      resolveReady = (v) => {
        order.push("ready");
        r(v);
      };
    });
    Object.defineProperty(navigator, "serviceWorker", {
      configurable: true,
      value: { register, getRegistration, ready },
    });
    (globalThis as { Notification?: unknown }).Notification = {
      requestPermission: async () => "granted",
    };
    window.localStorage.clear();
  });

  it("подписывается только после того, как worker стал активным", async () => {
    const pending = enablePush({ enabled: true, public_key: KEY });
    await new Promise((r) => setTimeout(r, 0));
    expect(subscribe).not.toHaveBeenCalled();
    resolveReady({ pushManager: { getSubscription: async () => existing, subscribe } });
    expect(await pending).toBe("on");
    expect(order).toEqual(["register", "ready", "subscribe"]);
    expect(register).toHaveBeenCalledWith("/sw.js", { scope: "/", updateViaCache: "none" });
    expect(pushFlagOn()).toBe(true);
  });

  it("подписку со старым ключом сервера меняет на новую", async () => {
    const unsubscribe = vi.fn(async () => true);
    existing = {
      endpoint: "https://fcm.googleapis.com/fcm/send/old",
      options: { applicationServerKey: bytes(1, 2, 3) },
      unsubscribe,
      toJSON: () => ({}),
    };
    resolveReady({ pushManager: { getSubscription: async () => existing, subscribe } });
    expect(await enablePush({ enabled: true, public_key: KEY })).toBe("on");
    expect(unsubscribe).toHaveBeenCalled();
    expect(subscribe).toHaveBeenCalled();
    expect(apiPost).toHaveBeenCalledWith("/notifications/push/unsubscribe", {
      endpoint: "https://fcm.googleapis.com/fcm/send/old",
    });
  });

  it("подписку с тем же ключом не трогает", async () => {
    const unsubscribe = vi.fn();
    existing = {
      endpoint: "https://fcm.googleapis.com/fcm/send/same",
      options: { applicationServerKey: bytes(0x00, 0xff, 0xbf) },
      unsubscribe,
      toJSON: () => ({ endpoint: "https://fcm.googleapis.com/fcm/send/same", keys: {} }),
    };
    resolveReady({ pushManager: { getSubscription: async () => existing, subscribe } });
    expect(await enablePush({ enabled: true, public_key: KEY })).toBe("on");
    expect(unsubscribe).not.toHaveBeenCalled();
    expect(subscribe).not.toHaveBeenCalled();
  });

  it("браузер не сообщает ключ — подписку не трогает", async () => {
    expect(subscriptionKeyDiffers(null, new Uint8Array([1]))).toBe(false);
    expect(subscriptionKeyDiffers(undefined, new Uint8Array([1]))).toBe(false);
  });

  it("проверка обновления sw.js не прошла — прежняя регистрация и подписка остаются", async () => {
    existing = {
      endpoint: "https://fcm.googleapis.com/fcm/send/kept",
      unsubscribe: vi.fn(),
      toJSON: () => ({}),
    };
    register.mockRejectedValueOnce(new TypeError("offline"));
    expect(await currentSubscription()).toBe(existing);
    expect(getRegistration).toHaveBeenCalledWith("/");
  });

  it("переключение признака сразу слышно в этой же вкладке", () => {
    const heard = vi.fn();
    window.addEventListener(PUSH_CHANGE_EVENT, heard);
    setPushFlag(true);
    setPushFlag(false);
    window.removeEventListener(PUSH_CHANGE_EVENT, heard);
    expect(heard).toHaveBeenCalledTimes(2);
  });
});
