import React, { useState, useEffect, useCallback } from 'react';
import axios from 'axios';
import { Plus, Trash2, RefreshCw, X } from 'lucide-react';
import './App.css';

// The hosted site serves the API from the same domain under /api.
const API_URL = (
  process.env.REACT_APP_LIVE_API_URL ||
  (process.env.NODE_ENV === 'production' ? '/api' : 'http://localhost:8000')
).replace(/\/$/, '');

function App() {
  const [transactions, setTransactions] = useState([]);
  const [recurringTransactions, setRecurringTransactions] = useState([]);
  const [summary, setSummary] = useState({ income: 0, expenses: 0, balance: 0 });
  const [showForm, setShowForm] = useState(false);
  const [showRecommendations, setShowRecommendations] = useState(false);
  const [recommendations, setRecommendations] = useState('');
  const [loadingRecommendations, setLoadingRecommendations] = useState(false);
  const [statusMessage, setStatusMessage] = useState('');
  const [errorMessage, setErrorMessage] = useState('');
  const [features, setFeatures] = useState({ email_recovery: false, groq_recommendations: false });
  const [token, setToken] = useState(localStorage.getItem('token') || null);
  const [showLogin, setShowLogin] = useState(true);
  const [isRegistering, setIsRegistering] = useState(false);
  const [startingDemo, setStartingDemo] = useState(false);
  const [showForgotPassword, setShowForgotPassword] = useState(false);
  const [showForgotUsername, setShowForgotUsername] = useState(false);
  const [showResetPassword, setShowResetPassword] = useState(false);
  const [authForm, setAuthForm] = useState({
    username: '',
    email: '',
    password: ''
  });
  const [resetForm, setResetForm] = useState({
    email: '',
    newPassword: '',
    confirmPassword: '',
    resetCode: ''
  });
  const [captcha, setCaptcha] = useState({ question: '', captcha_id: '', answer: '' });
  const [formData, setFormData] = useState({
    type: 'Expense',
    amount: '',
    category: 'Dine out',
    date: new Date().toISOString().split('T')[0],
    description: '',
    isRecurring: false,
    interval: 'monthly'
  });

  const expenseCategories = ['Dine out', 'Gas/Fares', 'Shopping', 'Entertainment', 'Bills', 'Savings', 'Other'];
  const incomeCategories = ['Job', 'Freelance', 'Gift', 'Other'];

  const getErrorMessage = (error, fallback) => (
    error.response?.data?.detail || error.response?.data?.message || fallback
  );

  const clearNotices = () => {
    setStatusMessage('');
    setErrorMessage('');
  };

  useEffect(() => {
    axios.get(`${API_URL}/features`)
      .then((response) => setFeatures(response.data))
      .catch((error) => console.error('Failed to fetch feature availability:', error));
  }, []);

  useEffect(() => {
    if (showForgotPassword || showForgotUsername) {
      fetchCaptcha();
    }
  }, [showForgotPassword, showForgotUsername]);

  const handleLogout = useCallback(() => {
    localStorage.removeItem('token');
    setToken(null);
    setShowLogin(true);
    setTransactions([]);
    setRecurringTransactions([]);
    setSummary({ income: 0, expenses: 0, balance: 0 });
    setStatusMessage('');
    setErrorMessage('');
  }, []);

  const fetchData = useCallback(async () => {
    if (!token) {
      return;
    }

    try {
      const headers = { Authorization: `Bearer ${token}` };
      const [transRes, recRes, sumRes] = await Promise.all([
        axios.get(`${API_URL}/transactions`, { headers }),
        axios.get(`${API_URL}/recurring`, { headers }),
        axios.get(`${API_URL}/summary`, { headers })
      ]);
      setTransactions(transRes.data);
      setRecurringTransactions(recRes.data);
      setSummary(sumRes.data);
    } catch (error) {
      console.error('Error fetching data:', error);
      if (error.response?.status === 401) {
        handleLogout();
      }
    }
  }, [handleLogout, token]);

  useEffect(() => {
    if (token) {
      setShowLogin(false);
      fetchData();
    }
  }, [fetchData, token]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    clearNotices();
    try {
      const headers = { Authorization: `Bearer ${token}` };
      const transactionData = {
        type: formData.type,
        amount: parseFloat(formData.amount),
        category: formData.category,
        date: formData.date,
        description: formData.description,
        interval: formData.interval
      };

      if (formData.isRecurring) {
        await axios.post(`${API_URL}/recurring`, transactionData, { headers });
        setStatusMessage('Recurring transaction saved.');
      } else {
        await axios.post(`${API_URL}/transactions`, transactionData, { headers });
        setStatusMessage('Transaction added.');
      }

      setFormData({
        type: 'Expense',
        amount: '',
        category: 'Dine out',
        date: new Date().toISOString().split('T')[0],
        description: '',
        isRecurring: false,
        interval: 'monthly'
      });
      setShowForm(false);
      fetchData();
    } catch (error) {
      console.error('Error adding transaction:', error);
      setErrorMessage(getErrorMessage(error, 'Could not add the transaction. Please try again.'));
    }
  };

  const deleteTransaction = async (id) => {
    clearNotices();
    try {
      const headers = { Authorization: `Bearer ${token}` };
      await axios.delete(`${API_URL}/transactions/${id}`, { headers });
      setStatusMessage('Transaction deleted.');
      fetchData();
    } catch (error) {
      console.error('Error deleting transaction:', error);
      setErrorMessage(getErrorMessage(error, 'Could not delete the transaction.'));
    }
  };

  const deleteRecurring = async (id) => {
    clearNotices();
    try {
      const headers = { Authorization: `Bearer ${token}` };
      await axios.delete(`${API_URL}/recurring/${id}`, { headers });
      setStatusMessage('Recurring transaction deleted.');
      fetchData();
    } catch (error) {
      console.error('Error deleting recurring transaction:', error);
      setErrorMessage(getErrorMessage(error, 'Could not delete the recurring transaction.'));
    }
  };

  const applyRecurring = async () => {
    clearNotices();
    try {
      const headers = { Authorization: `Bearer ${token}` };
      const response = await axios.post(`${API_URL}/apply-recurring`, {}, { headers });
      setStatusMessage(response.data.message || 'Recurring transactions applied.');
      fetchData();
    } catch (error) {
      console.error('Error applying recurring transactions:', error);
      setErrorMessage(getErrorMessage(error, 'Could not apply recurring transactions.'));
    }
  };

  const clearAll = async () => {
    if (window.confirm('Are you sure you want to clear all transactions?')) {
      try {
        clearNotices();
        const headers = { Authorization: `Bearer ${token}` };
        await axios.delete(`${API_URL}/clear-all`, { headers });
        setStatusMessage('All transactions cleared.');
        fetchData();
      } catch (error) {
        console.error('Error clearing transactions:', error);
        setErrorMessage(getErrorMessage(error, 'Could not clear transactions.'));
      }
    }
  };

  const getRecommendations = async () => {
    setLoadingRecommendations(true);
    try {
      const headers = { Authorization: `Bearer ${token}` };
      const response = await axios.get(`${API_URL}/recommendations`, { headers });
      setRecommendations(response.data.recommendations);
      setShowRecommendations(true);
    } catch (error) {
      console.error('Error getting recommendations:', error);
      setErrorMessage(getErrorMessage(error, 'AI recommendations are unavailable until GROQ_API_KEY is configured.'));
    } finally {
      setLoadingRecommendations(false);
    }
  };

  const handleLogin = async (e) => {
    e.preventDefault();
    try {
      const formData = new URLSearchParams();
      formData.append('username', authForm.username);
      formData.append('password', authForm.password);

      const response = await axios.post(`${API_URL}/token`, formData, {
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' }
      });

      const accessToken = response.data.access_token;
      localStorage.setItem('token', accessToken);
      setToken(accessToken);
      setShowLogin(false);
      setAuthForm({ username: '', email: '', password: '' });
      clearNotices();
    } catch (error) {
      console.error('Login error:', error);
      alert('Login failed. Please check your credentials.');
    }
  };

  const handleDemo = async () => {
    setStartingDemo(true);
    try {
      const response = await axios.post(`${API_URL}/demo`);
      localStorage.setItem('token', response.data.access_token);
      setToken(response.data.access_token);
      setShowLogin(false);
      clearNotices();
    } catch (error) {
      console.error('Demo error:', error);
      alert(getErrorMessage(error, 'The demo could not start. Please try again in a minute.'));
    } finally {
      setStartingDemo(false);
    }
  };

  const handleRegister = async (e) => {
    e.preventDefault();
    try {
      await axios.post(`${API_URL}/register`, authForm);
      alert('Registration successful! Please login.');
      setIsRegistering(false);
      setAuthForm({ username: authForm.username, email: '', password: '' });
    } catch (error) {
      console.error('Registration error:', error);
      alert('Registration failed. Username or email may already exist.');
    }
  };

  const fetchCaptcha = async () => {
    try {
      const response = await axios.get(`${API_URL}/captcha`);
      setCaptcha(response.data);
    } catch (error) {
      console.error('Failed to fetch CAPTCHA:', error);
    }
  };

  const handleForgotPassword = async (e) => {
    e.preventDefault();
    try {
      const payload = {
        email: resetForm.email
      };
      if (captcha.captcha_id && captcha.answer) {
        payload.captcha_id = captcha.captcha_id;
        payload.captcha_answer = captcha.answer;
      }
      await axios.post(`${API_URL}/forgot-password`, payload);
      alert('If the email exists, a password reset code has been sent');
      setShowForgotPassword(false);
      setShowResetPassword(true);
      setResetForm({ email: '', newPassword: '', confirmPassword: '', resetCode: '' });
      setCaptcha({ question: '', captcha_id: '', answer: '' });
    } catch (error) {
      console.error('Forgot password error:', error);
      alert('Failed to send password reset email');
    }
  };

  const handleResetPassword = async (e) => {
    e.preventDefault();
    if (resetForm.newPassword !== resetForm.confirmPassword) {
      alert('Passwords do not match');
      return;
    }
    if (!resetForm.resetCode || resetForm.resetCode.length !== 6) {
      alert('Please enter the 6-digit code from your email');
      return;
    }
    try {
      await axios.post(`${API_URL}/reset-password`, {
        token: resetForm.resetCode,
        new_password: resetForm.newPassword
      });
      alert('Password has been reset successfully. Please login with your new password.');
      setShowResetPassword(false);
      setShowLogin(true);
      setResetForm({ email: '', newPassword: '', confirmPassword: '', resetCode: '' });
    } catch (error) {
      console.error('Reset password error:', error);
      alert('Failed to reset password. The code may be invalid or expired.');
    }
  };

  const handleForgotUsername = async (e) => {
    e.preventDefault();
    try {
      const payload = {
        email: resetForm.email
      };
      if (captcha.captcha_id && captcha.answer) {
        payload.captcha_id = captcha.captcha_id;
        payload.captcha_answer = captcha.answer;
      }
      await axios.post(`${API_URL}/forgot-username`, payload);
      alert('If the email exists, your username has been sent');
      setShowForgotUsername(false);
      setResetForm({ email: '', newPassword: '', confirmPassword: '', resetCode: '' });
      setCaptcha({ question: '', captcha_id: '', answer: '' });
    } catch (error) {
      console.error('Forgot username error:', error);
      alert('Failed to send username email');
    }
  };

  return (
    <div className="app-shell min-h-screen p-6 md:p-8">
      <div className="app-container max-w-6xl mx-auto">
        {showLogin ? (
          <div className="flex items-center justify-center min-h-[80vh]">
            <div className="bg-white rounded-lg p-8 shadow-sm w-full max-w-md border border-gray-200">
              <h2 className="text-2xl font-semibold text-center mb-6 text-gray-800">
                {isRegistering ? 'Create Account' : 'Login'}
              </h2>
              <form onSubmit={isRegistering ? handleRegister : handleLogin} className="space-y-4">
                {isRegistering && (
                  <div>
                    <label className="block text-gray-700 mb-2">Email</label>
                    <input
                      type="email"
                      value={authForm.email}
                      onChange={(e) => setAuthForm({ ...authForm, email: e.target.value })}
                      className="w-full p-3 border rounded-lg"
                      required
                    />
                  </div>
                )}
                <div>
                  <label className="block text-gray-700 mb-2">Username</label>
                  <input
                    type="text"
                    value={authForm.username}
                    onChange={(e) => setAuthForm({ ...authForm, username: e.target.value })}
                    className="w-full p-3 border rounded-lg"
                    required
                  />
                </div>
                <div>
                  <label className="block text-gray-700 mb-2">Password</label>
                  <input
                    type="password"
                    value={authForm.password}
                    onChange={(e) => setAuthForm({ ...authForm, password: e.target.value })}
                    className="w-full p-3 border rounded-lg"
                    required
                  />
                </div>
                <button
                  type="submit"
                  className="w-full bg-gray-800 text-white py-3 rounded-lg font-medium hover:bg-gray-700 transition"
                >
                  {isRegistering ? 'Register' : 'Login'}
                </button>
              </form>
              {!isRegistering && (
                <button
                  type="button"
                  onClick={handleDemo}
                  disabled={startingDemo}
                  className="w-full mt-3 bg-white text-gray-800 py-3 rounded-lg font-medium border border-gray-300 hover:bg-gray-50 transition disabled:opacity-50"
                >
                  {startingDemo ? 'Starting demo...' : 'Try the demo, no account needed'}
                </button>
              )}
              {!isRegistering && (
                <div className="mt-4 space-y-2">
                  <button
                    onClick={() => { setShowForgotPassword(true); setShowLogin(false); }}
                    className="w-full text-gray-600 font-medium hover:text-gray-800 text-sm disabled:opacity-40 disabled:cursor-not-allowed"
                    disabled={!features.email_recovery}
                    title={features.email_recovery ? 'Reset your password by email' : 'Email recovery is not configured'}
                  >
                    Forgot Password?
                  </button>
                  <button
                    onClick={() => { setShowForgotUsername(true); setShowLogin(false); }}
                    className="w-full text-gray-600 font-medium hover:text-gray-800 text-sm disabled:opacity-40 disabled:cursor-not-allowed"
                    disabled={!features.email_recovery}
                    title={features.email_recovery ? 'Receive your username by email' : 'Email recovery is not configured'}
                  >
                    Forgot Username?
                  </button>
                </div>
              )}
              <p className="text-center mt-4 text-gray-600">
                {isRegistering ? 'Already have an account?' : "Don't have an account?"}
                <button
                  onClick={() => setIsRegistering(!isRegistering)}
                  className="text-gray-800 font-medium ml-2 hover:underline"
                >
                  {isRegistering ? 'Login' : 'Register'}
                </button>
              </p>
            </div>
          </div>
        ) : showForgotPassword ? (
          <div className="flex items-center justify-center min-h-[80vh]">
            <div className="bg-white rounded-lg p-8 shadow-sm w-full max-w-md border border-gray-200">
              <h2 className="text-2xl font-semibold text-center mb-6 text-gray-800">
                Forgot Password
              </h2>
              <form onSubmit={handleForgotPassword} className="space-y-4">
                <div>
                  <label className="block text-gray-700 mb-2">Email</label>
                  <input
                    type="email"
                    value={resetForm.email}
                    onChange={(e) => setResetForm({ ...resetForm, email: e.target.value })}
                    className="w-full p-3 border rounded-lg"
                    required
                  />
                </div>
                {captcha.question && (
                  <div>
                    <label className="block text-gray-700 mb-2">Security Check: {captcha.question}</label>
                    <input
                      type="text"
                      value={captcha.answer}
                      onChange={(e) => setCaptcha({ ...captcha, answer: e.target.value })}
                      className="w-full p-3 border rounded-lg"
                      required
                      placeholder="Enter your answer"
                    />
                  </div>
                )}
                <button
                  type="submit"
                  className="w-full bg-gray-800 text-white py-3 rounded-lg font-medium hover:bg-gray-700 transition"
                >
                  Send Reset Code
                </button>
              </form>
              <p className="text-center mt-4 text-gray-600">
                <button
                  onClick={() => { setShowForgotPassword(false); setShowLogin(true); }}
                  className="text-gray-800 font-medium hover:underline"
                >
                  Back to Login
                </button>
              </p>
            </div>
          </div>
        ) : showForgotUsername ? (
          <div className="flex items-center justify-center min-h-[80vh]">
            <div className="bg-white rounded-lg p-8 shadow-sm w-full max-w-md border border-gray-200">
              <h2 className="text-2xl font-semibold text-center mb-6 text-gray-800">
                Forgot Username
              </h2>
              <form onSubmit={handleForgotUsername} className="space-y-4">
                <div>
                  <label className="block text-gray-700 mb-2">Email</label>
                  <input
                    type="email"
                    value={resetForm.email}
                    onChange={(e) => setResetForm({ ...resetForm, email: e.target.value })}
                    className="w-full p-3 border rounded-lg"
                    required
                  />
                </div>
                {captcha.question && (
                  <div>
                    <label className="block text-gray-700 mb-2">Security Check: {captcha.question}</label>
                    <input
                      type="text"
                      value={captcha.answer}
                      onChange={(e) => setCaptcha({ ...captcha, answer: e.target.value })}
                      className="w-full p-3 border rounded-lg"
                      required
                      placeholder="Enter your answer"
                    />
                  </div>
                )}
                <button
                  type="submit"
                  className="w-full bg-gray-800 text-white py-3 rounded-lg font-medium hover:bg-gray-700 transition"
                >
                  Send Username
                </button>
              </form>
              <p className="text-center mt-4 text-gray-600">
                <button
                  onClick={() => { setShowForgotUsername(false); setShowLogin(true); }}
                  className="text-gray-800 font-medium hover:underline"
                >
                  Back to Login
                </button>
              </p>
            </div>
          </div>
        ) : showResetPassword ? (
          <div className="flex items-center justify-center min-h-[80vh]">
            <div className="bg-white rounded-lg p-8 shadow-sm w-full max-w-md border border-gray-200">
              <h2 className="text-2xl font-semibold text-center mb-6 text-gray-800">
                Reset Password
              </h2>
              <form onSubmit={handleResetPassword} className="space-y-4">
                <div>
                  <label className="block text-gray-700 mb-2">6-Digit Code from Email</label>
                  <input
                    type="text"
                    value={resetForm.resetCode}
                    onChange={(e) => setResetForm({ ...resetForm, resetCode: e.target.value })}
                    className="w-full p-3 border rounded-lg"
                    required
                    maxLength={6}
                    placeholder="123456"
                  />
                </div>
                <div>
                  <label className="block text-gray-700 mb-2">New Password</label>
                  <input
                    type="password"
                    value={resetForm.newPassword}
                    onChange={(e) => setResetForm({ ...resetForm, newPassword: e.target.value })}
                    className="w-full p-3 border rounded-lg"
                    required
                  />
                </div>
                <div>
                  <label className="block text-gray-700 mb-2">Confirm New Password</label>
                  <input
                    type="password"
                    value={resetForm.confirmPassword}
                    onChange={(e) => setResetForm({ ...resetForm, confirmPassword: e.target.value })}
                    className="w-full p-3 border rounded-lg"
                    required
                  />
                </div>
                <button
                  type="submit"
                  className="w-full bg-gray-800 text-white py-3 rounded-lg font-medium hover:bg-gray-700 transition"
                >
                  Reset Password
                </button>
              </form>
              <p className="text-center mt-4 text-gray-600">
                <button
                  onClick={() => { setShowResetPassword(false); setShowLogin(true); }}
                  className="text-gray-800 font-medium hover:underline"
                >
                  Back to Login
                </button>
              </p>
            </div>
          </div>
        ) : (
          <>
            <div className="text-center mb-8 flex flex-col sm:flex-row items-start sm:items-center gap-4 justify-between">
              <div className="text-left">
                <h1 className="text-3xl font-semibold text-gray-800 mb-2">
                  Personal Finance Tracker
                </h1>
                <p className="text-gray-600">Track your income and expenses</p>
              </div>
              <button
                onClick={handleLogout}
                className="bg-gray-200 text-gray-800 px-4 py-2 rounded-lg hover:bg-gray-300 transition"
              >
                Logout
              </button>
            </div>

        {(statusMessage || errorMessage) && (
          <div className={`notice ${errorMessage ? 'notice-error' : 'notice-success'} mb-6`}>
            {errorMessage || statusMessage}
          </div>
        )}

        {/* Summary Cards */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-6 mb-8">
          <div className="bg-white rounded-lg p-6 shadow-sm border border-gray-200">
            <div className="mb-2">
              <span className="text-gray-600">Total Income</span>
            </div>
            <p className="text-2xl font-semibold text-gray-800">${summary.income.toFixed(2)}</p>
          </div>
          <div className="bg-white rounded-lg p-6 shadow-sm border border-gray-200">
            <div className="mb-2">
              <span className="text-gray-600">Total Expenses</span>
            </div>
            <p className="text-2xl font-semibold text-gray-800">${summary.expenses.toFixed(2)}</p>
          </div>
          <div className="bg-white rounded-lg p-6 shadow-sm border border-gray-200">
            <div className="mb-2">
              <span className="text-gray-600">Balance</span>
            </div>
            <p className="text-2xl font-semibold text-gray-800">
              ${summary.balance.toFixed(2)}
            </p>
          </div>
        </div>

        {/* Action Buttons */}
        <div className="flex flex-wrap gap-4 mb-8">
          <button
            onClick={() => setShowForm(!showForm)}
            className="bg-white text-gray-800 px-6 py-3 rounded-lg font-medium hover:bg-gray-50 transition flex items-center gap-2 border border-gray-200"
          >
            <Plus className="w-5 h-5" />
            Add Transaction
          </button>
          <button
            onClick={applyRecurring}
            className="bg-white text-gray-800 px-6 py-3 rounded-lg font-medium hover:bg-gray-50 transition flex items-center gap-2 border border-gray-200"
          >
            <RefreshCw className="w-5 h-5" />
            Apply Recurring
          </button>
          <button
            onClick={getRecommendations}
            disabled={loadingRecommendations}
            className="bg-gray-800 text-white px-6 py-3 rounded-lg font-medium hover:bg-gray-700 transition disabled:opacity-50"
            title={features.groq_recommendations ? 'AI-powered recommendations' : 'Recommendations based on your transaction totals'}
          >
            {loadingRecommendations ? 'Loading...' : 'Recommendations'}
          </button>
          <button
            onClick={clearAll}
            className="bg-red-600 text-white px-6 py-3 rounded-lg font-medium hover:bg-red-700 transition"
          >
            Clear All
          </button>
        </div>

        {/* Add Transaction Form */}
        {showForm && (
          <div className="bg-white rounded-lg p-6 shadow-sm border border-gray-200 mb-8">
            <h2 className="text-xl font-semibold mb-4 text-gray-800">Add Transaction</h2>
            <form onSubmit={handleSubmit} className="space-y-4">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div>
                  <label className="block text-gray-700 mb-2">Type</label>
                  <select
                    value={formData.type}
                    onChange={(e) => setFormData({ ...formData, type: e.target.value, category: e.target.value === 'Expense' ? 'Dine out' : 'Job' })}
                    className="w-full p-3 border rounded-lg"
                  >
                    <option value="Expense">Expense</option>
                    <option value="Income">Income</option>
                  </select>
                </div>
                <div>
                  <label className="block text-gray-700 mb-2">Amount ($)</label>
                  <input
                    type="number"
                    step="0.01"
                    min="0.01"
                    value={formData.amount}
                    onChange={(e) => setFormData({ ...formData, amount: e.target.value })}
                    className="w-full p-3 border rounded-lg"
                    required
                  />
                </div>
                <div>
                  <label className="block text-gray-700 mb-2">Category</label>
                  <select
                    value={formData.category}
                    onChange={(e) => setFormData({ ...formData, category: e.target.value })}
                    className="w-full p-3 border rounded-lg"
                  >
                    {(formData.type === 'Expense' ? expenseCategories : incomeCategories).map(cat => (
                      <option key={cat} value={cat}>{cat}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-gray-700 mb-2">Date</label>
                  <input
                    type="date"
                    value={formData.date}
                    onChange={(e) => setFormData({ ...formData, date: e.target.value })}
                    className="w-full p-3 border rounded-lg"
                    required
                  />
                </div>
                <div className="md:col-span-2">
                  <label className="block text-gray-700 mb-2">Description (optional)</label>
                  <input
                    type="text"
                    value={formData.description}
                    onChange={(e) => setFormData({ ...formData, description: e.target.value })}
                    className="w-full p-3 border rounded-lg"
                  />
                </div>
                <div className="md:col-span-2">
                  <label className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={formData.isRecurring}
                      onChange={(e) => setFormData({ ...formData, isRecurring: e.target.checked })}
                      className="w-5 h-5"
                    />
                    <span className="text-gray-700">Will this be a recurring transaction?</span>
                  </label>
                </div>
                {formData.isRecurring && (
                  <div className="md:col-span-2">
                    <label className="block text-gray-700 mb-2">Interval</label>
                    <select
                      value={formData.interval}
                      onChange={(e) => setFormData({ ...formData, interval: e.target.value })}
                      className="w-full p-3 border rounded-lg"
                    >
                      <option value="weekly">Weekly</option>
                      <option value="biweekly">Biweekly</option>
                      <option value="monthly">Monthly</option>
                      <option value="yearly">Yearly</option>
                    </select>
                  </div>
                )}
              </div>
              <button
                type="submit"
                className="w-full bg-gray-800 text-white py-3 rounded-lg font-medium hover:bg-gray-700 transition"
              >
                Add Transaction
              </button>
            </form>
          </div>
        )}

        {/* Transaction History */}
        <div className="bg-white rounded-lg p-6 shadow-sm border border-gray-200 mb-8">
          <h2 className="text-xl font-semibold mb-4 text-gray-800">Transaction History</h2>
          {transactions.length === 0 ? (
            <p className="text-gray-500 text-center py-8">No transactions yet</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="border-b">
                    <th className="text-left p-3">Date</th>
                    <th className="text-left p-3">Type</th>
                    <th className="text-left p-3">Category</th>
                    <th className="text-left p-3">Amount</th>
                    <th className="text-left p-3">Description</th>
                    <th className="text-left p-3">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {transactions.map((trans) => (
                    <tr key={trans.id} className="border-b hover:bg-gray-50">
                      <td className="p-3">{trans.date}</td>
                      <td className="p-3">
                        <span className={`px-2 py-1 rounded text-sm ${trans.type === 'Income' ? 'bg-gray-100 text-gray-800' : 'bg-gray-100 text-gray-800'}`}>
                          {trans.type}
                        </span>
                      </td>
                      <td className="p-3">{trans.category}</td>
                      <td className="p-3 font-semibold text-gray-800">
                        ${trans.amount.toFixed(2)}
                      </td>
                      <td className="p-3 text-gray-600">{trans.description || '-'}</td>
                      <td className="p-3">
                        <button
                          onClick={() => deleteTransaction(trans.id)}
                          className="text-gray-600 hover:text-gray-800"
                        >
                          <Trash2 className="w-5 h-5" />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Recurring Transactions */}
        {recurringTransactions.length > 0 && (
          <div className="bg-white rounded-lg p-6 shadow-sm border border-gray-200">
            <h2 className="text-xl font-semibold mb-4 text-gray-800">Recurring Transactions</h2>
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="border-b">
                    <th className="text-left p-3">Type</th>
                    <th className="text-left p-3">Category</th>
                    <th className="text-left p-3">Amount</th>
                    <th className="text-left p-3">Interval</th>
                    <th className="text-left p-3">Last Applied</th>
                    <th className="text-left p-3">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {recurringTransactions.map((trans) => (
                    <tr key={trans.id} className="border-b hover:bg-gray-50">
                      <td className="p-3">
                        <span className={`px-2 py-1 rounded text-sm ${trans.type === 'Income' ? 'bg-gray-100 text-gray-800' : 'bg-gray-100 text-gray-800'}`}>
                          {trans.type}
                        </span>
                      </td>
                      <td className="p-3">{trans.category}</td>
                      <td className="p-3 font-semibold text-gray-800">
                        ${trans.amount.toFixed(2)}
                      </td>
                      <td className="p-3 capitalize">{trans.interval || 'monthly'}</td>
                      <td className="p-3">{trans.last_applied}</td>
                      <td className="p-3">
                        <button
                          onClick={() => deleteRecurring(trans.id)}
                          className="text-gray-600 hover:text-gray-800"
                        >
                          <Trash2 className="w-5 h-5" />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

{/* AI Recommendations Modal */}
        {showRecommendations && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
            <div className="bg-white rounded-lg p-6 shadow-sm border border-gray-200 max-w-2xl w-full max-h-[80vh] overflow-y-auto">
              <div className="flex items-center justify-between mb-4">
                <h2 className="text-xl font-semibold text-gray-800">
                  Financial Recommendations
                </h2>
                <button
                  onClick={() => setShowRecommendations(false)}
                  className="text-gray-500 hover:text-gray-700"
                  aria-label="Close recommendations"
                  title="Close"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>
              <div className="prose prose-sm max-w-none">
                <p className="whitespace-pre-wrap text-gray-700">{recommendations}</p>
              </div>
            </div>
          </div>
        )}
        </>
        )}
      </div>
    </div>
  );
}

export default App;
