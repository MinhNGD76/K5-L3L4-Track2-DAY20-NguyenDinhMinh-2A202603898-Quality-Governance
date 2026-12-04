package orders_authz

import rego.v1

# Từ chối mặc định: mọi request không đi hết chuỗi kiểm dưới đây đều bị deny.
default allow := false

# Principal phải đến từ registry tin cậy và khớp danh tính trong request.
known if {
	is_object(input.principal)
	input.principal.principal_id == input.request.principal_id
}

role_ok if input.principal.role == "agent"

action_ok if input.request.action == "read"

resource_ok if input.request.resource == "orders_agent"

# Vùng được cấp lấy từ principal; vùng tự khai trong request chỉ được phép trùng với nó.
region_ok if {
	is_string(input.principal.region)
	input.principal.region != ""
	input.request.region == input.principal.region
}

# Mã lý do theo đúng thứ tự trong docs/POLICY.md, giống PDP Python.
reason := "UNKNOWN_PRINCIPAL" if {
	not known
} else := "ROLE_DENIED" if {
	not role_ok
} else := "ACTION_DENIED" if {
	not action_ok
} else := "RESOURCE_DENIED" if {
	not resource_ok
} else := "REGION_DENIED" if {
	not region_ok
} else := "ALLOW_REGION"

allow if reason == "ALLOW_REGION"

# Chỉ công bố vùng tin cậy khi cho phép; deny thì region không xác định.
region := input.principal.region if allow
