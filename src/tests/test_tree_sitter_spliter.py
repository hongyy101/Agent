from tree_sitter import Language, Parser
import tree_sitter_java as tsjava

# 包装成 Language 对象
JAVA_LANG = Language(tsjava.language())
# 新版：构造 Parser 时直接传语言，不再有 set_language
parser = Parser(JAVA_LANG)

source_code = """
public class UserService {
    public User getUserById(Long id) {
        if (id == null) {
            throw new IllegalArgumentException("id 不能为空");
        }
        return userMapper.selectById(id);
    }

    public void saveUser(User user) {
        if (user.getName() == null || user.getName().isEmpty()) {
            throw new IllegalArgumentException("用户名不能为空");
        }
        userMapper.insert(user);
    }
}
"""

source_bytes = source_code.encode("utf-8")
tree = parser.parse(source_bytes)
root = tree.root_node

def collect_semantic_nodes(node):
    nodes = []
    target_types = {"class_declaration", "method_declaration"}
    if node.type in target_types:
        nodes.append(node)
    for child in node.children:
        nodes.extend(collect_semantic_nodes(child))
    return nodes

semantic_nodes = collect_semantic_nodes(root)

chunks = []
for n in semantic_nodes:
    start = n.start_byte
    end = n.end_byte
    text = source_bytes[start:end].decode("utf-8")
    chunks.append(text)

for i, c in enumerate(chunks, 1):
    print(f"chunk {i}:\n{c}\n")
