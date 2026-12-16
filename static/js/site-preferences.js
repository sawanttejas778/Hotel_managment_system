(function () {
  const storageKey = 'swaad-settings';
  const defaults = {
    notify_orders: false,
    sound_alert: false,
    dark_theme: true,
    language: 'mr',
    refresh_interval: 15,
    keep_awake: false,
    font_size: 'normal'
  };
  const booleanKeys = [
    'notify_orders',
    'sound_alert',
    'dark_theme',
    'keep_awake'
  ];

  function normalize(value) {
    const result = { ...defaults };
    if (!value || typeof value !== 'object' || Array.isArray(value)) return result;
    booleanKeys.forEach(key => {
      if (typeof value[key] === 'boolean') result[key] = value[key];
      else if (value[key] === '1' || value[key] === 1) result[key] = true;
      else if (value[key] === '0' || value[key] === 0) result[key] = false;
    });
    if (['mr', 'en', 'hi'].includes(value.language)) result.language = value.language;
    if ([0, 5, 15, 30, 60].includes(Number(value.refresh_interval))) {
      result.refresh_interval = Number(value.refresh_interval);
    }
    if (['small', 'normal', 'large'].includes(value.font_size)) result.font_size = value.font_size;
    return result;
  }

  function load() {
    try {
      const saved = localStorage.getItem(storageKey);
      if (saved !== null) return normalize(JSON.parse(saved));
      const legacyTheme = localStorage.getItem('swaad-theme');
      return legacyTheme === 'light' || legacyTheme === 'dark'
        ? { ...defaults, dark_theme: legacyTheme === 'dark' }
        : { ...defaults };
    } catch (error) {
      console.warn('Unable to read device preferences.', error);
      return { ...defaults };
    }
  }

  let preferences = load();
  let wakeLock = null;

  function apply() {
    const root = document.documentElement;
    root.dataset.theme = preferences.dark_theme ? 'dark' : 'light';
    root.dataset.fontSize = preferences.font_size;
    root.lang = preferences.language;
  }

  function syncControls() {
    document.querySelectorAll('[data-device-setting]').forEach(control => {
      const key = control.dataset.deviceSetting;
      if (!(key in preferences)) return;
      if (control.type === 'checkbox') control.checked = preferences[key];
      else control.value = String(preferences[key]);
    });
  }

  async function syncWakeLock() {
    if (!preferences.keep_awake || !navigator.wakeLock || document.hidden) {
      if (wakeLock) {
        try {
          await wakeLock.release();
        } catch (error) {
          console.warn('Unable to release the screen wake lock.', error);
        } finally {
          wakeLock = null;
        }
      }
      return;
    }
    if (wakeLock) return;
    try {
      wakeLock = await navigator.wakeLock.request('screen');
      wakeLock.addEventListener('release', () => {
        wakeLock = null;
      });
    } catch (error) {
      console.warn('Unable to keep the screen awake.', error);
    }
  }

  function save(changes) {
    preferences = normalize({ ...preferences, ...changes });
    localStorage.setItem(storageKey, JSON.stringify(preferences));
    apply();
    if (
      changes.notify_orders
      && preferences.notify_orders
      && 'Notification' in window
      && Notification.permission === 'default'
    ) {
      Notification.requestPermission().catch(error => {
        console.warn('Unable to request notification permission.', error);
      });
    }
    syncWakeLock();
    return { ...preferences };
  }

  function reset() {
    preferences = { ...defaults };
    localStorage.removeItem(storageKey);
    localStorage.removeItem('swaad-theme');
    localStorage.removeItem('swaad-known-order-ids');
    apply();
    syncControls();
    syncWakeLock();
    return { ...preferences };
  }

  apply();
  window.SwaadDeviceSettings = {
    get: () => ({ ...preferences }),
    save,
    reset,
    syncControls
  };

  document.addEventListener('DOMContentLoaded', () => {
    syncControls();
    document.querySelectorAll('[data-device-setting]').forEach(control => {
      control.addEventListener('change', () => {
        const key = control.dataset.deviceSetting;
        const value = control.type === 'checkbox' ? control.checked : control.value;
        const status = document.getElementById('deviceSettingStatus');
        try {
          save({ [key]: value });
          if (status) status.textContent = 'या डिव्हाइसवर सेटिंग जतन केली.';
        } catch (error) {
          console.error('Unable to save device preferences.', error);
          syncControls();
          if (status) status.textContent = 'सेटिंग जतन करता आली नाही.';
        }
      });
    });

    syncWakeLock();
    document.addEventListener('visibilitychange', () => {
      syncWakeLock();
    });
  });
})();
