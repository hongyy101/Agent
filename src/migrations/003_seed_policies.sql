INSERT INTO tool_policy (tool_name, role, decision) VALUES
('fake_search', 'user', 'allow'),
('fake_search', 'guest', 'deny'),
('fake_weather', 'user', 'allow'),
('fake_weather', 'guest', 'require_approval'),
('fake_weather_http', 'user', 'allow'),
('fake_weather_http', 'guest', 'deny'),
('get_user_info', 'user', 'allow'),
('get_user_info', 'guest', 'allow'),
('delete_user', 'user', 'require_approval'),
('delete_user', 'admin', 'require_approval'),
('search_docs', 'user', 'allow'),
('search_docs', 'guest', 'deny'),
('get_order', 'user', 'allow'),
('get_order', 'guest', 'deny')
ON CONFLICT (tool_name, role) DO NOTHING;