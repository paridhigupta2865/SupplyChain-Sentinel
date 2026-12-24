import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { getStoredToken, setStoredToken } from '../services/api';
import { api } from '../services/endpoints';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  const logout = useCallback(() => {
    setStoredToken(null);
    setUser(null);
  }, []);

  useEffect(() => {
    const handleUnauth = () => logout();
    window.addEventListener('sentinel:unauthorized', handleUnauth);

    const token = getStoredToken();
    if (!token) {
      setLoading(false);
      return () => window.removeEventListener('sentinel:unauthorized', handleUnauth);
    }

    api
      .me()
      .then(setUser)
      .catch(() => logout())
      .finally(() => setLoading(false));

    return () => window.removeEventListener('sentinel:unauthorized', handleUnauth);
  }, [logout]);

  const login = async (email, password) => {
    const res = await api.login(email, password);
    setStoredToken(res.access_token);
    setUser(res.user);
    return res.user;
  };

  const register = async (fullName, email, password) => {
    const res = await api.register(fullName, email, password);
    setStoredToken(res.access_token);
    setUser(res.user);
    return res.user;
  };

  return (
    <AuthContext.Provider value={{ user, loading, login, register, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}
