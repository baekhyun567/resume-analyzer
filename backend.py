from flask import Flask, request, jsonify
from flask_cors import CORS
import PyPDF2
import re
import os

app = Flask(__name__)
CORS(app)

cache = {}

def clean_text(text):
    """清理PDF提取的乱码"""
    text = re.sub(r'\s+', ' ', text)
    text = re.sub(r'[^\w\s\u4e00-\u9fff@.-]', ' ', text)
    return text.strip()

def extract_info(text):
    """增强版信息提取"""
    info = {
        "name": None,  # 识别不到就保持None
        "phone": None,
        "email": None,
        "address": None,
        "tags": [],  # 提炼的关键标签：本科、杭州、党员等
        "job_intent": None,
        "expected_salary": None,
        "work_years": None,
        "education": None,
        "projects": [],
        "skills": []
    }
    
    lines = [line.strip() for line in text.split('\n') if line.strip()]
    text_lower = text.lower()
    
    # 1. 电话、邮箱
    phone = re.search(r'1[3-9]\d{9}', text)
    if phone:
        info["phone"] = phone.group(0)
    
    email = re.search(r'[\w.-]+@[\w.-]+\.\w+', text)
    if email:
        info["email"] = email.group(0)
    
        # 2. 姓名识别（更严格，识别不到就留空）
    candidates = []
    
    # 策略A：找"姓名"关键字
    for line in lines:
        if '姓名' in line and '姓名' != line.strip():
            parts = re.findall(r'[\u4e00-\u9fff]{2,4}', line)
            for part in parts:
                if part not in ['姓名', '名字']:
                    candidates.append((part, 'keyword'))
                    break
    
    # 策略B：找"我是"、"我叫"
    for line in lines[:10]:
        match = re.search(r'我[是叫]\s*([\u4e00-\u9fff]{2,4})', line)
        if match:
            candidates.append((match.group(1), 'self_intro'))
    
    # 策略C：第一行纯中文（简历标题）
    for line in lines[:3]:
        clean = re.sub(r'[#\-:：\s]', '', line)
        if re.match(r'^[\u4e00-\u9fff]{2,4}$', clean):
            candidates.append((clean, 'first_line'))
    
    # 策略D：在电话附近找
    if info["phone"]:
        for i, line in enumerate(lines):
            if info["phone"] in line:
                for delta in range(-2, 3):
                    idx = i + delta
                    if 0 <= idx < len(lines):
                        found = re.findall(r'[\u4e00-\u9fff]{2,4}', lines[idx])
                        for name in found:
                            if len(name) >= 2:
                                candidates.append((name, 'near_contact'))
    
    # 投票选姓名（超严格排除）
    if candidates:
        from collections import Counter
        names = [c[0] for c in candidates]
        name_counts = Counter(names)
        
        # 严格排除非人名词（包含所有可能的干扰词）
        exclude = {
            '简历', '求职', '应聘', '个人', '简介', '基本信息', 
            '自我评价', '教育经历', '男', '女', '中共党员', '党员',
            '电话', '邮箱', '手机', '地址', '年龄', '性别',
            '本科', '硕士', '博士', '大学', '学院', '专业', '专科',
            '模型', '算法', '框架', '接口', '模块', '系统',
            '前端', '后端', '测试', '开发', '运维', '产品',
            '人工智能', '智能', '科技', '技术', '项目', '经历',
            '工作', '经验', '负责', '管理', '执行', '推进',
            '通过', '运用', '结合', '解决', '提升', '开展',
            '根据', '实现', '完成', '确保', '了解', '参观',
            '优秀', '良好', '扎实', '熟练', '具备', '能够',
            '以及', '并且', '不断', '持续', '有效', '实时',
            '优秀学生', '学生', '干部', '团员', '志愿者',
            '一等奖', '二等奖', '三等奖', '奖学金', '荣誉',
            '英语', '四级', '六级', 'CET', '计算机', '设计',
            ' Ridge', 'LSTM', 'CNN', 'RNN', 'GPT', 'BERT',
            'input', 'output', 'api', 'web', 'app'
        }
        
        # 找出现次数最多且不在排除列表的
        for name, count in name_counts.most_common():
            if name not in exclude and len(name) >= 2:
                # 额外检查：不能包含在排除词中
                is_valid = True
                for ex in exclude:
                    if ex in name or name in ex:
                        is_valid = False
                        break
                if is_valid:
                    info["name"] = name
                    break
        
        # 如果没找到高频词，按顺序检查候选
        if not info["name"]:
            for name, source in candidates:
                if name not in exclude and len(name) >= 2:
                    is_valid = True
                    for ex in exclude:
                        if ex in name or name in ex:
                            is_valid = False
                            break
                    if is_valid:
                        info["name"] = name
                        break
    
    # 如果还是没识别到，保持None（前端会提示用户填写）
    # info["name"] 保持 None
    
    # 3. 提炼关键标签（而不是显示全文）
    tags = []
    
    # 学历标签
    if '本科' in text:
        tags.append('本科')
        info["education"] = '本科'
    elif '硕士' in text:
        tags.append('硕士')
        info["education"] = '硕士'
    elif '博士' in text:
        tags.append('博士')
        info["education"] = '博士'
    
    # 地点标签
    city_match = re.search(r'(杭州|北京|上海|广州|深圳|南京|武汉|成都|西安|重庆)', text)
    if city_match:
        tags.append(city_match.group(1))
        info["address"] = city_match.group(1)
    
    # 政治面貌
    if '中共党员' in text or '党员' in text:
        tags.append('党员')
    
    # 获奖情况
    awards = []
    if '一等奖' in text or '特等奖' in text:
        awards.append('一等奖学金')
    if '二等奖' in text:
        awards.append('二等奖')
    if '优秀' in text:
        awards.append('优秀学生')
    tags.extend(awards[:2])  # 最多显示2个
    
    # 英语等级
    if '英语六级' in text or 'CET-6' in text:
        tags.append('英语六级')
    elif '英语四级' in text or 'CET-4' in text:
        tags.append('英语四级')
    
    info["tags"] = tags
    
    # 4. 工作年限
    year_patterns = [
        r'(\d+)\s*年.*经验',
        r'工作\s*(\d+)\s*年',
        r'(\d+)\s*年以上.*经验'
    ]
    for pattern in year_patterns:
        match = re.search(pattern, text)
        if match:
            info["work_years"] = int(match.group(1))
            break
    
    # 5. 求职意向、薪资
    intent_match = re.search(r'(?:求职意向|应聘岗位|目标职位)[：:：\s]+(.{2,10})', text)
    if intent_match:
        info["job_intent"] = intent_match.group(1).strip()
    
    salary_match = re.search(r'(?:期望薪资|薪资要求)[：:：\s]+(.+?)(?:\n|$)', text)
    if salary_match:
        info["expected_salary"] = salary_match.group(1).strip()[:20]
    
    # 6. 项目经历（提取标题和角色）
    projects = []
    in_project = False
    
    for i, line in enumerate(lines):
        # 找项目标题（年份开头或包含"项目"）
        if re.match(r'^\d{4}[\.年-]', line) or ('项目' in line and len(line) < 50):
            # 收集项目信息
            project_text = line
            # 看下一行是不是角色（负责人、参与人等）
            if i + 1 < len(lines):
                next_line = lines[i + 1]
                if any(role in next_line for role in ['负责人', '参与人', '核心成员', '组长']):
                    project_text += ' | ' + next_line.strip()
            
            if len(project_text) > 10 and len(projects) < 3:
                projects.append(project_text[:60])
    
    # 如果没找到，找"项目经历"后面的内容
    if not projects:
        for i, line in enumerate(lines):
            if '项目经历' in line or '项目经验' in line:
                # 收集接下来的3行
                for j in range(i+1, min(i+4, len(lines))):
                    if len(lines[j]) > 10 and '教育' not in lines[j] and '工作' not in lines[j]:
                        projects.append(lines[j][:60])
                        if len(projects) >= 2:
                            break
                break
    
    info["projects"] = projects
    
    # 7. 技能
    skill_keywords = [
        'python', 'java', 'c++', 'c', 'javascript', 'js', 'typescript',
        'go', 'golang', 'rust', 'php', 'swift', 'kotlin',
        'r语言', 'matlab', 'sql', 'shell', 'bash',
        '前端', 'html', 'css', 'react', 'vue', 'angular',
        '后端', 'flask', 'django', 'spring', 'springboot', 'express',
        'mysql', 'postgresql', 'oracle', 'mongodb', 'redis',
        'ai', '人工智能', '机器学习', '深度学习', 'tensorflow', 'pytorch',
        '数据分析', '数据挖掘', 'nlp', '计算机视觉', 'opencv',
        'linux', 'docker', 'kubernetes', 'k8s', 'git',
        '微信小程序', 'uniapp', 'flutter', 'android', 'ios',
        'ridge', '模型训练', '预测', 'excel'  # 新增项目相关技能
    ]
    
    for skill in skill_keywords:
        if skill in text_lower:
            info["skills"].append(skill)
    
    info["skills"] = sorted(list(set(info["skills"])))
    
    return info

def calculate_match(resume_text, job_text, resume_info=None):
    """修复版匹配评分"""
    job_lower = job_text.lower()
    resume_lower = resume_text.lower()
    
    # 1. 技能匹配率（0-40分）
    # 提取岗位关键词（更智能）
    job_words = set()
    
    # 技术关键词
    tech_pattern = r'python|java|c\+\+|javascript|js|前端|后端|ai|人工智能|机器学习|深度学习|sql|数据库|flask|django|react|vue|docker|linux'
    tech_matches = re.findall(tech_pattern, job_lower)
    job_words.update(tech_matches)
    
    # 通用能力词
    ability_words = ['项目经验', '本科', '硕士', '党员', '英语', '沟通', '团队']
    for word in ability_words:
        if word in job_lower:
            job_words.add(word)
    
    # 如果没有提取到，用简单分词
    if not job_words:
        job_words = set(re.findall(r'[a-zA-Z+#]+|\w{2,4}', job_lower))
    
    resume_words = set(resume_lower.split())
    
    # 技能匹配计算
    matched = job_words & resume_words
    all_keywords = job_words | resume_words
    
    if all_keywords:
        skill_rate = (len(matched) / len(all_keywords)) * 40
    else:
        skill_rate = 20
    
    # 2. 经验匹配（0-30分）- 修复：应届生也有基础分
    exp_score = 15  # 基础分
    
    if resume_info:
        # 有项目经历加分
        if resume_info.get('projects') and len(resume_info['projects']) > 0:
            exp_score += 10  # 有项目+10分
        
        # 工作年限
        if resume_info.get('work_years'):
            req_years = re.search(r'(\d+)\s*年', job_lower)
            if req_years:
                required = int(req_years.group(1))
                actual = resume_info['work_years']
                if actual >= required:
                    exp_score += 5
                else:
                    exp_score -= 5
        else:
            # 没有写年限，但有项目，给中等分
            if resume_info.get('projects'):
                exp_score = 20
    
    exp_score = max(5, min(30, exp_score))
    
    # 3. 学历匹配（0-20分）
    edu_score = 10
    
    if resume_info and resume_info.get('education'):
        edu_levels = {'博士': 20, '硕士': 18, '本科': 15, '大专': 10}
        candidate_edu = edu_levels.get(resume_info['education'], 10)
        
        # 岗位要求
        if '本科' in job_lower or '应届生' in job_lower:
            if resume_info['education'] in ['本科', '硕士', '博士']:
                edu_score = 20
            else:
                edu_score = 10
        elif '硕士' in job_lower:
            if resume_info['education'] in ['硕士', '博士']:
                edu_score = 20
            else:
                edu_score = 12
        
        # 党员加分
        if '党员' in job_lower and resume_info.get('tags'):
            if '党员' in resume_info['tags']:
                edu_score += 5
    
    edu_score = min(20, edu_score)
    
    # 4. 项目经历（0-10分）- 修复：确保有项目就能得分
    project_score = 0
    
    if resume_info and resume_info.get('projects'):
        project_count = len(resume_info['projects'])
        # 每个项目3分，最多10分
        project_score = min(project_count * 3 + 2, 10)  # +2基础分，确保有项目就有分
    
    # 如果没有项目，但有"项目经验"字样，给5分
    elif '项目' in resume_lower:
        project_score = 5
    
    # 总分
    total = skill_rate + exp_score + edu_score + project_score
    total = min(100, max(0, total))
    
    # 生成分析建议
    analysis_parts = []
    
    if skill_rate >= 25:
        analysis_parts.append("技能匹配度良好")
    elif skill_rate >= 15:
        analysis_parts.append("技能基本匹配")
    else:
        missing = list(job_words - resume_words)[:3]
        if missing:
            analysis_parts.append(f"建议补充{', '.join(missing)}等技能")
        else:
            analysis_parts.append("建议提升技术能力")
    
    if exp_score >= 20:
        analysis_parts.append("项目经验丰富")
    elif exp_score >= 15:
        analysis_parts.append("有一定项目经验")
    else:
        analysis_parts.append("建议积累更多实践经验")
    
    if resume_info:
        if resume_info.get('education') in ['博士', '硕士', '本科']:
            analysis_parts.append(f"{resume_info['education']}学历符合要求")
        if resume_info.get('tags') and '党员' in resume_info['tags']:
            analysis_parts.append("党员身份加分")
    
    return {
        "skill_match_rate": round(skill_rate / 40 * 100, 1),
        "experience_relevance": round(exp_score / 30 * 100, 1),
        "education_match": round(edu_score / 20 * 100, 1),
        "project_score": round(project_score, 1),
        "overall_score": round(total, 1),
        "matched_keywords": list(matched)[:8],
        "missing_keywords": list(job_words - resume_words)[:8],
        "analysis": "；".join(analysis_parts) + "。"
    }

@app.route('/')
def home():
    return "简历分析系统运行中！"

@app.route('/upload', methods=['POST'])
def upload():
    """上传PDF并解析"""
    if 'file' not in request.files:
        return jsonify({"error": "没有文件"}), 400
    
    file = request.files['file']
    
    if not file.filename.endswith('.pdf'):
        return jsonify({"error": "只支持PDF文件"}), 400
    
    try:
        pdf_reader = PyPDF2.PdfReader(file)
        text = ""
        for page in pdf_reader.pages:
            text += page.extract_text() or ""
        
        clean = clean_text(text)
        info = extract_info(clean)
        
        file_id = file.filename.replace('.pdf', '')
        cache[file_id] = {
            "text": clean,
            "info": info
        }
        
        return jsonify({
            "success": True,
            "file_id": file_id,
            "info": info,
            "page_count": len(pdf_reader.pages),
            "text_preview": clean[:200] + "..."
        })
        
    except Exception as e:
        return jsonify({"error": f"解析失败：{str(e)}"}), 500

@app.route('/match', methods=['POST'])
def match():
    """匹配岗位"""
    data = request.get_json()
    
    file_id = data.get('file_id')
    job_desc = data.get('job_description', '')
    resume_info = data.get('resume_info', {})
    
    if file_id not in cache:
        return jsonify({"error": "找不到简历"}), 404
    
    resume_data = cache[file_id]
    display_info = resume_info if resume_info else resume_data['info']
    
    result = calculate_match(resume_data['text'], job_desc, display_info)
    
    return jsonify({
        "file_id": file_id,
        "match_result": result,
        "resume_info": display_info
    })

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=True)